import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createHash, X509Certificate } from 'node:crypto'
import { once } from 'node:events'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createServer } from 'node:https'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { setTimeout as pause } from 'node:timers/promises'
import { pathToFileURL } from 'node:url'
import { connectBrowserPipe } from './ph_browser_cdp.mjs'

const PREF = 'helium.global_privacy_control'

async function until(check, label) {
  for (let attempt = 0; attempt < 80; attempt++) {
    try {
      const result = await check()
      if (result) return result
    } catch (error) {
      if (error.message !== 'Cannot find default execution context' &&
          error.message !== 'Inspected target navigated or closed') throw error
    }
    await pause(125)
  }
  throw new Error(label)
}

async function withBrowser(binary, directory, profile, spki, check) {
  const browser = spawn(binary, [
    '--headless', '--no-first-run', '--allow-chrome-scheme-url', '--remote-debugging-pipe',
    '--disable-background-networking', '--disable-crash-reporter', '--disable-extensions',
    '--ignore-certificate-errors-spki-list=' + spki,
    ...(process.platform === 'darwin' ? ['--use-mock-keychain'] : []),
    '--user-data-dir=' + directory, '--profile-directory=' + profile, 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'] })
  const stopped = once(browser, 'exit').catch(() => undefined)
  let stderr = ''
  browser.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-2000) })
  const send = connectBrowserPipe(browser)

  async function attach({ targetId }) {
    return (await send('Target.attachToTarget', { targetId, flatten: true })).sessionId
  }

  let failure
  try {
    await once(browser, 'spawn')
    const page = await until(async () => (await send('Target.getTargets')).targetInfos
      .find(target => target.type === 'page' && target.url === 'about:blank'),
    'Le profil de test n’a pas ouvert d’onglet.')
    await check({
      send,
      session: await attach(page),
      open: async options => attach(await send('Target.createTarget', { url: 'about:blank', ...options })),
    })
  } catch (error) {
    failure = error
    if (stderr) console.error(stderr)
    throw error
  } finally {
    if (browser.pid && browser.exitCode === null && browser.signalCode === null) {
      // Browser.close flushes Chromium preferences before the next launch.
      void send('Browser.close').catch(() => undefined)
      const exit = await Promise.race([stopped, pause(10000, null, { ref: false })])
      if (!exit) {
        browser.kill('SIGKILL')
        await stopped
      }
      if (!failure) assert.deepEqual(exit, [0, null], 'Arrêt propre du navigateur')
    }
  }
}

async function evaluate(send, session, expression) {
  const reply = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, session)
  assert.ok(!reply.exceptionDetails, reply.exceptionDetails?.exception?.description ?? reply.exceptionDetails?.text)
  return reply.result.value
}

async function navigate(send, session, url, ready) {
  const navigation = await send('Page.navigate', { url }, session)
  assert.ok(!navigation.errorText, navigation.errorText)
  return until(() => evaluate(send, session, ready), `Page de test non chargée (${url})`)
}

async function verifySignal(send, session, origin, enabled) {
  await evaluate(send, session, 'delete globalThis.gpcProbe')
  const observed = await navigate(send, session, origin, 'globalThis.gpcProbe')
  assert.deepEqual(observed, { headers: expectedHeaders(enabled), value: enabled })
  await verifySubrequests(send, session, enabled)
}

function expectedHeaders(enabled) {
  return { gpc: enabled ? '1' : null, dnt: null }
}

async function verifySubrequests(send, session, enabled) {
  const subrequests = await evaluate(send, session, `(async () => {
    await navigator.serviceWorker.register('/service-worker.js');
    await navigator.serviceWorker.ready;
    if (!navigator.serviceWorker.controller) {
      await new Promise(resolve => navigator.serviceWorker.addEventListener('controllerchange', resolve, { once: true }));
    }
    const response = await fetch('/headers', { cache: 'no-store' });
    const verdict = await fetch('/tester', {
      method: 'POST', credentials: 'same-origin', cache: 'no-store', referrerPolicy: 'no-referrer',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ check: 'gpc' }),
    });
    const forwarded = await fetch('/forwarded', { cache: 'no-store' });
    const worker = new Worker('/worker.js');
    const result = new Promise((resolve, reject) => {
      worker.onmessage = event => resolve(event.data);
      worker.onerror = event => reject(Error(event.message));
    });
    const frame = document.createElement('iframe');
    const loaded = new Promise((resolve, reject) => {
      frame.onload = () => resolve(frame.contentWindow.gpcProbe);
      frame.onerror = reject;
    });
    frame.src = '/frame';
    document.body.append(frame);
    return { value: navigator.globalPrivacyControl, fetch: await response.json(), post: await verdict.json(),
      forwarded: await forwarded.json(), worker: await result, frame: await loaded };
  })()`)
  const headers = expectedHeaders(enabled)
  assert.deepEqual(subrequests, {
    value: enabled,
    fetch: headers,
    post: headers,
    forwarded: { headers, forwarded: true },
    worker: { value: enabled, script: headers, fetch: headers },
    frame: { value: enabled, headers },
  })
}

async function withPrivate({ send, open }, check) {
  const context = await send('Target.createBrowserContext')
  try {
    await check(await open(context))
  } finally {
    await send('Target.disposeBrowserContext', context)
  }
}

async function verifyToggle({ send, open }, enabled, change = false) {
  const session = await open()
  await navigate(send, session, 'chrome://settings/security', `(() => {
    const settings = document.querySelector('settings-ui')?.shadowRoot;
    if (!settings) return false;
    function findToggle(root) {
      const toggle = root.querySelector('#globalPrivacyControlToggle');
      if (toggle) return toggle;
      for (const element of root.querySelectorAll('*')) {
        const found = element.shadowRoot && findToggle(element.shadowRoot);
        if (found) return found;
      }
    }
    const control = findToggle(settings);
    if (typeof control?.pref?.value !== 'boolean') return false;
    globalThis.phGpcToggle = control;
    return true;
  })()`)
  const current = await evaluate(send, session, 'phGpcToggle.pref.value')
  if (enabled !== undefined) assert.equal(current, enabled)
  if (change) {
    await evaluate(send, session, `phGpcToggle.shadowRoot.querySelector('cr-toggle').click()`)
    await until(() => evaluate(send, session, `new Promise(resolve =>
      chrome.settingsPrivate.getPref(${JSON.stringify(PREF)}, pref => resolve(pref.value === ${!current})))`),
    'L’interrupteur n’a pas modifié le réglage de profil.')
  }
  return current
}

export async function checkGlobalPrivacyControl(binary, previousBinary) {
  const [key, cert] = await Promise.all(['key', 'cert'].map(name =>
    readFile(new URL(`./testdata/gpc-https-${name}.pem`, import.meta.url))))
  const spki = new X509Certificate(cert).publicKey.export({ type: 'spki', format: 'der' })
  const fingerprint = createHash('sha256').update(spki).digest('base64')
  const server = createServer({ key, cert }, (request, response) => {
    const headers = { gpc: request.headers['sec-gpc'] ?? null, dnt: request.headers.dnt ?? null }
    response.setHeader('Cache-Control', 'no-store')
    switch (request.url) {
      case '/':
      case '/frame':
        response.setHeader('Content-Type', 'text/html; charset=utf-8')
        response.end(`<!doctype html><body><script>window.gpcProbe = {
          headers: ${JSON.stringify(headers).replaceAll('<', '\\u003c')},
          value: navigator.globalPrivacyControl
        };</script>`)
        break
      case '/headers':
      case '/forwarded':
      case '/tester':
        response.setHeader('Content-Type', 'application/json')
        response.end(JSON.stringify(headers))
        break
      case '/service-worker.js':
        response.setHeader('Content-Type', 'text/javascript')
        response.end(`self.addEventListener('install', event => event.waitUntil(self.skipWaiting()));
          self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
          self.addEventListener('fetch', event => {
            if (new URL(event.request.url).pathname !== '/forwarded') return;
            event.respondWith(fetch(event.request).then(response => response.json())
              .then(headers => Response.json({ headers, forwarded: true })));
          });`)
        break
      case '/worker.js':
        response.setHeader('Content-Type', 'text/javascript')
        response.end(`fetch('/headers').then(response => response.json()).then(headers => postMessage({
          value: navigator.globalPrivacyControl, script: ${JSON.stringify(headers)}, fetch: headers
        }));`)
        break
      default:
        response.writeHead(404).end()
    }
  })
  const directory = await mkdtemp(join(tmpdir(), 'ph-gpc-'))
  try {
    server.listen(0, '127.0.0.1')
    await once(server, 'listening')
    const origin = `https://127.0.0.1:${server.address().port}/`
    const run = (profile, check) => withBrowser(binary, directory, profile, fingerprint, check)

    if (previousBinary) {
      await withBrowser(previousBinary, directory, 'Migrated', fingerprint, async browser => {
        const wasEnabled = await verifyToggle(browser, undefined, true)
        if (!wasEnabled) await verifyToggle(browser, true, true)
      })
      await run('Migrated', async browser => {
        await verifySignal(browser.send, browser.session, origin, false)
        await verifyToggle(browser, false)
      })
      console.log('Choix GPC désactivé conservé depuis le binaire précédent.')
    }

    await run('Default', async browser => {
      const { send, session } = browser
      await verifySignal(send, session, origin, true)
      await withPrivate(browser, async privateSession => {
        await verifySignal(send, privateSession, origin, true)
        await verifyToggle(browser, true, true)
        await verifySubrequests(send, session, true)
        await verifySubrequests(send, privateSession, true)
        await verifySignal(send, session, origin, false)
        await verifySignal(send, privateSession, origin, false)
      })
    })
    await run('Profile 1', async browser => {
      await verifySignal(browser.send, browser.session, origin, true)
      await verifyToggle(browser, true)
    })
    await run('Default', async browser => {
      await verifySignal(browser.send, browser.session, origin, false)
      await verifyToggle(browser, false, true)
      await verifySubrequests(browser.send, browser.session, false)
      await verifySignal(browser.send, browser.session, origin, true)
    })
    console.log('GPC vérifié sur HTTPS, dans les workers et en navigation privée, avec deux profils et redémarrage.')
  } finally {
    server.closeAllConnections()
    await new Promise(resolve => server.close(resolve))
    await rm(directory, { recursive: true, force: true })
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  assert.ok(process.argv[2], 'Usage: node check_ph_gpc.mjs <exécutable ph> [exécutable précédent]')
  await checkGlobalPrivacyControl(resolve(process.argv[2]), process.argv[3] && resolve(process.argv[3]))
}
