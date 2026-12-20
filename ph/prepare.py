#!/usr/bin/env python3
"""Prepare the same ph browser sources and portal on macOS and Windows."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from apply_custom_strings import apply_product_name, apply_strings, apply_webui_links
from install_ph_activation import install, install_file


ROOT = Path(__file__).resolve().parent
CUSTOM = ROOT / 'custom'
PORTAL_FILES = ('home.css', 'home.js', 'public-sans.woff2')
COMMON_PATCHES = (
    'webui.patch', 'activation/activation.patch', 'activation/dns-management.patch',
    'activation/dns-group-fallback.patch', 'ghostery-lab.patch',
    'vaultwarden-lab.patch', 'downloads.patch', 'sidebar.patch',
    'ph-navigation.patch', 'home-url.patch', 'cyber-demo.patch',
    'safe-search.patch',
    'gpc.patch',
    'profile-branding.patch',
)


def revision(repository):
    return subprocess.check_output(
        ['git', '-C', repository, 'rev-parse', 'HEAD'], text=True).strip()


def apply_patch(patch, chromium, patch_bin):
    command = [patch_bin, '-d', chromium, '-p1', '--fuzz=0', '--no-backup-if-mismatch',
               '--batch', '-i', patch]
    check = subprocess.run([*command, '--forward', '--dry-run'], capture_output=True)
    if check.returncode == 0:
        subprocess.run([*command, '--forward', '--silent'], check=True)
    elif subprocess.run([*command, '--reverse', '--dry-run'],
                        capture_output=True).returncode != 0:
        sys.stderr.buffer.write(check.stdout + check.stderr)
        raise ValueError(f'Cannot apply {patch.name} to {chromium}')


def stage_portal(platform_repo, output):
    assets = os.environ.get('PH_HOME_ASSETS_DIR')
    expected = os.environ.get('PH_DASHBOARD_REVISION')
    if assets:
        if not expected or not re.fullmatch(r'[0-9a-f]{40}', expected):
            raise ValueError('PH_HOME_ASSETS_DIR requires a full PH_DASHBOARD_REVISION')
        return Path(assets).resolve(), expected

    portal = Path(os.environ.get('PH_DASHBOARD_SOURCE_DIR', platform_repo.parent / 'ph.fr'))
    portal_sha = revision(portal)
    if expected and portal_sha != expected:
        raise ValueError(f'Expected portal {expected}, found {portal_sha}')
    if expected:
        subprocess.run(['git', '-C', portal, 'diff', '--quiet', 'HEAD', '--',
                        'package.json', 'package-lock.json', 'vite.browser-home.config.ts',
                        'resources', 'public', 'modules'], check=True)
    if os.name == 'nt':
        node = Path(subprocess.check_output(
            ['node', '-p', 'process.execPath'], text=True).strip())
        npm = [node, node.parent / 'node_modules/npm/bin/npm-cli.js']
    else:
        npm = ['npm']
    subprocess.run([*npm, 'run', 'build:browser-home', '--', '--outDir', output],
                   cwd=portal, check=True)
    return output, portal_sha


def prepare(args):
    chromium = args.chromium.resolve()
    platform_repo = args.platform_repo.resolve()
    core_sha = revision(ROOT)
    platform_sha = revision(platform_repo)
    names = list(COMMON_PATCHES)
    if args.platform == 'mac':
        names.extend(('storage.patch', 'mac-notifications.patch'))
    else:
        names.append('windows-identity.patch')
    portal_target = chromium / 'components/ph_activation/resources'

    with tempfile.TemporaryDirectory(prefix='ph-home-') as workspace:
        assets, portal_sha = stage_portal(platform_repo, Path(workspace))
        for filename in PORTAL_FILES:
            if not (assets / filename).is_file():
                raise ValueError(f'Missing portal asset {filename} in {assets}')

        install(CUSTOM / 'activation/chromium', chromium)
        for name in names:
            apply_patch(CUSTOM / name, chromium, args.patch_bin)
        apply_strings(CUSTOM, chromium)
        apply_webui_links(chromium)
        apply_product_name(CUSTOM, chromium)
        configure_branding(chromium, args.platform)
        if args.platform == 'mac':
            for entry in (CUSTOM / 'resources.txt').read_text(encoding='utf-8').splitlines():
                if entry.strip() and not entry.lstrip().startswith('#'):
                    source, destination = entry.split()
                    install_file(CUSTOM / source, chromium / destination)
        else:
            install_file(CUSTOM / 'assets/ph.ico', chromium / 'chrome/app/theme/chromium/win/chromium.ico')

        for filename in PORTAL_FILES:
            install_file(assets / filename, portal_target / filename)

    metadata = {'helium': core_sha, 'portal': portal_sha, 'packaging': platform_sha,
                'chromium': (ROOT.parent / 'chromium_version.txt').read_text().strip(),
                'platform': args.platform}
    path = chromium / 'ph-build.json'
    content = json.dumps(metadata, indent=2) + '\n'
    if not path.is_file() or path.read_text(encoding='utf-8') != content:
        path.write_text(content, encoding='utf-8')


def configure_branding(chromium, platform):
    path = chromium / 'chrome/app/theme/chromium/BRANDING'
    original = path.read_text(encoding='utf-8')
    fields = {
        'COMPANY_FULLNAME': 'ph.fr',
        'COMPANY_SHORTNAME': 'ph.fr',
    }
    if platform == 'mac':
        team = os.environ.get('PH_MACOS_TEAM_ID', '')
        if team and not re.fullmatch(r'[A-Z0-9]{10}', team):
            raise ValueError('Invalid PH_MACOS_TEAM_ID')
        fields.update(MAC_BUNDLE_ID='fr.ph.browser', MAC_TEAM_ID=team)
    else:
        fields.update(PRODUCT_FULLNAME='ph', PRODUCT_SHORTNAME='ph',
                      PRODUCT_INSTALLER_FULLNAME='ph Installer',
                      PRODUCT_INSTALLER_SHORTNAME='ph Installer')
    content = original
    for key, value in fields.items():
        content, count = re.subn(rf'^{key}=.*$', f'{key}={value}', content, flags=re.M)
        if count != 1:
            raise ValueError(f'Expected one {key} in {path}, found {count}')
    if content != original:
        path.write_text(content, encoding='utf-8')


def gn_args(args):
    if args.dev:
        print('ph_activation_enable_local = true')
    options = [
        ('PH_ACTIVATION_SERVER_ORIGIN', 'ph_activation_server_origin',
         r'https://[a-z0-9.-]+(?::[0-9]{1,5})?/?'),
        ('PH_CONFIGURATION_ROOT_PUBLIC_KEY', 'ph_configuration_root_public_key',
         r'[A-Za-z0-9_-]{43}'),
        ('PH_BROWSER_UPDATE_ORIGIN', 'ph_browser_update_origin',
         r'https://[a-z0-9.-]+(?::[0-9]{1,5})?/?'),
    ]
    if args.platform == 'mac':
        options.append(('PH_ACTIVATION_KEYCHAIN_ACCESS_GROUP',
                        'ph_activation_keychain_access_group', r'[A-Za-z0-9._-]+'))
    for env, flag, pattern in options:
        value = os.environ.get(env)
        if value:
            if not re.fullmatch(pattern, value):
                raise ValueError(f'Invalid {env}')
            print(f'{flag} = "{value}"')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    apply = commands.add_parser('apply')
    apply.add_argument('--chromium', type=Path, required=True)
    apply.add_argument('--platform-repo', type=Path, required=True)
    apply.add_argument('--patch-bin', type=Path, required=True)
    flags = commands.add_parser('gn-args')
    flags.add_argument('--dev', action='store_true')
    for command in (apply, flags):
        command.add_argument('--platform', choices=('mac', 'win'), required=True)
    args = parser.parse_args()
    try:
        (prepare if args.command == 'apply' else gn_args)(args)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'ph preparation: {error}\n')


if __name__ == '__main__':
    main()
