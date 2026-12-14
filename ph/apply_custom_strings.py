#!/usr/bin/env python3
"""Apply the local product strings and their GRIT translations."""

import json
import re
import sys
import xml.etree.ElementTree as xml
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'utils'))
from i18n_apply import get_parent_grd, parse_xtb_paths
from name_substitution_utils import add_grit_to_path, compute_fp, get_parser


def product_name(custom_dir):
    name = (custom_dir / 'product_name.txt').read_text(encoding='utf-8').strip()
    if not name or '\n' in name:
        raise ValueError('product_name.txt must contain one product name')
    return name


def replace_content(node, markup, expected_placeholders):
    content = xml.fromstring(f'<content>{markup}</content>')
    placeholders = Counter(child.get('name') for child in content)
    if any(child.tag != 'ph' for child in content) or placeholders != expected_placeholders:
        raise ValueError(f"incorrect GRIT placeholders for {node.get('name') or node.get('id')}")
    node.text = content.text
    node[:] = list(content)


def apply_strings(custom_dir, chromium_dir):
    name = product_name(custom_dir)
    entries = json.loads((custom_dir / 'strings.json').read_text(encoding='utf-8'))
    add_grit_to_path(chromium_dir)

    catalogs = {}
    originals = {}
    locales = {}

    def load(path):
        if path not in catalogs:
            catalogs[path] = xml.parse(path, get_parser()).getroot()
            originals[path] = xml.tostring(catalogs[path], encoding='utf-8', xml_declaration=True)
        return catalogs[path]

    for entry in entries:
        path = chromium_dir / entry['file']
        message_id = entry['id']
        section = f"{entry['section']}/" if 'section' in entry else ''
        matches = load(path).findall(f".//{section}message[@name='{message_id}']")
        if len(matches) != 1:
            raise ValueError(f'{path}: expected one {message_id}, found {len(matches)}')
        message, = matches
        placeholders = Counter(child.get('name') for child in message.findall('ph'))
        replace_content(message, entry['en'].replace('{name}', escape(name)), placeholders)

        if 'fr' not in entry:
            continue
        translation_id = compute_fp(message)
        parent = get_parent_grd(chromium_dir, entry['file'])
        if parent not in locales:
            locales[parent] = parse_xtb_paths(parent)
        for language in ('fr', 'fr-CA'):
            root = load(locales[parent][language])
            translation = root.find(f"./translation[@id='{translation_id}']")
            if translation is None:
                translation = xml.SubElement(root, 'translation', id=translation_id)
                translation.tail = '\n'
            replace_content(translation, entry.get(language, entry['fr']).replace('{name}', escape(name)),
                            placeholders)

    for path, catalog in catalogs.items():
        content = xml.tostring(catalog, encoding='utf-8', xml_declaration=True)
        if content != originals[path]:
            path.write_bytes(content)


def apply_webui_links(chromium_dir):
    """Move localized internal links and their resource IDs to ph://."""
    old_scheme, new_scheme = 'helium://', 'ph://'
    catalogs = ('chrome/app', 'components', 'ui/strings')
    translation_sets = (
        'chrome/app/resources/generated_resources_*.xtb',
        'components/strings/components_*strings_*.xtb',
        'ui/strings/translations/ui_strings_*.xtb',
    )
    updates = {}
    ids = {}
    for directory in catalogs:
        for path in (chromium_dir / directory).glob('*.grd*'):
            original = path.read_text(encoding='utf-8')
            updated = original.replace(old_scheme, new_scheme)
            if new_scheme not in updated:
                continue
            if updated != original:
                updates[path] = updated
            for message in xml.fromstring(updated, get_parser()).iter('message'):
                markup = xml.tostring(message, encoding='unicode')
                if new_scheme in markup:
                    previous = xml.fromstring(markup.replace(new_scheme, old_scheme))
                    old_id, new_id = compute_fp(previous), compute_fp(message)
                    if old_id != new_id:
                        ids[old_id] = new_id

    for pattern in translation_sets:
        for path in chromium_dir.glob(pattern):
            original = path.read_text(encoding='utf-8')
            updated = original.replace(old_scheme, new_scheme)
            for old_id, new_id in ids.items():
                old_attribute = f'<translation id="{old_id}"'
                new_attribute = f'<translation id="{new_id}"'
                if old_attribute in updated and new_attribute in updated:
                    raise ValueError(f'{path}: duplicate WebUI translation ID {new_id}')
                updated = updated.replace(old_attribute, new_attribute)
            if updated != original:
                updates[path] = updated

    for path, content in updates.items():
        path.write_text(content, encoding='utf-8')


BRAND = re.compile(r'(?<![./@])\bHelium\b(?! Authors\b|[.-]\w)')
FRENCH_ELISION = re.compile(r"\b([Dd]|[Qq]u)['’]Helium\b(?![.-]\w)")
CHROME_WEB_STORE = re.compile(r'\bHelium\s+Web\s*Store\b')
CHROME_OS = re.compile(r'\bHelium\s+OS\b')
XML_ATTRIBUTES = r'''(?:[^<>"']|"[^"]*"|'[^']*')*'''
GRIT_MESSAGE = re.compile(rf'<!--.*?-->|(<message\b{XML_ATTRIBUTES}>)(.*?)(</message>)', re.S)
TRANSLATION = re.compile(r'(<translation id=")(\d+)(">)(.*?)(</translation>)', re.S)
MESSAGE_MARKUP = re.compile(rf'(<!--.*?-->|<ph\b{XML_ATTRIBUTES}/>|<ph\b{XML_ATTRIBUTES}>.*?</ph>)', re.S)
ATTRIBUTION_IDS = {'IDS_ABOUT_VERSION_COMPANY_NAME', 'IDS_VERSION_UI_LICENSE'}
PRODUCT_CATALOGS = (
    'chrome/app/chromium_strings.grd',
    'chrome/app/generated_resources.grd',
    'components/components_chromium_strings.grd',
    'components/components_strings.grd',
    'components/privacy_sandbox_strings.grd',
    'extensions/strings/extensions_strings.grd',
    'ui/strings/ui_strings.grd',
)


def replace_brand(content, name, language):
    # Keep placeholder markup and XML entities intact for GRIT.
    if 'Helium' not in content:
        return content
    parts = MESSAGE_MARKUP.split(content)
    for index in range(0, len(parts), 2):
        value = CHROME_WEB_STORE.sub('Chrome Web Store', parts[index])
        value = CHROME_OS.sub('ChromeOS', value)
        if language in ('fr', 'fr-CA'):
            value = FRENCH_ELISION.sub(lambda match: f'{match[1]}e {name}', value)
        parts[index] = BRAND.sub(lambda _: name, value)
    return ''.join(parts)


def apply_product_name(custom_dir, chromium_dir):
    """Rebrand browser UI messages and retain their localized translations."""
    name = escape(product_name(custom_dir))
    add_grit_to_path(chromium_dir)
    updates = {}

    for catalog in PRODUCT_CATALOGS:
        parent = chromium_dir / catalog
        resources = [parent]
        changes = {}
        attributions = set()
        for path in resources:
            original = path.read_text(encoding='utf-8')
            for part in xml.fromstring(original, get_parser()).iter('part'):
                part_path = path.parent / part.get('file')
                if part_path.is_file() and not part_path.is_symlink():
                    resources.append(part_path)

            def rebrand_message(match):
                original_message = match[0]
                content = match[2]
                if content is None or 'Helium' not in content:
                    return original_message
                message = xml.fromstring(original_message)
                if message.get('name') in ATTRIBUTION_IDS:
                    attributions.add(compute_fp(message))
                    return original_message
                updated = match[1] + replace_brand(content, name, 'en') + match[3]
                old_id = compute_fp(message)
                new_id = compute_fp(xml.fromstring(updated))
                if old_id != new_id:
                    changes[old_id] = new_id
                return updated

            updated = GRIT_MESSAGE.sub(rebrand_message, original)
            if updated != original:
                updates[path] = updated

        for language, path in parse_xtb_paths(parent).items():
            original = path.read_text(encoding='utf-8')
            if not changes and 'Helium' not in original:
                continue
            existing = {match[2] for match in TRANSLATION.finditer(original)} if changes else set()

            def rebrand_translation(match):
                original_id = match[2]
                if original_id in attributions:
                    return match[0]
                new_id = changes.get(original_id, original_id)
                if new_id != original_id and new_id in existing:
                    return ''
                existing.add(new_id)
                return match[1] + new_id + match[3] + replace_brand(match[4], name, language) + match[5]

            updated = TRANSLATION.sub(rebrand_translation, original)
            if updated != original:
                updates[path] = updated

    for path, content in updates.items():
        path.write_text(content, encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit('Usage: apply_custom_strings.py CUSTOM_DIR CHROMIUM_DIR')
    try:
        custom_dir, chromium_dir = (Path(arg).resolve() for arg in sys.argv[1:])
        apply_strings(custom_dir, chromium_dir)
        apply_webui_links(chromium_dir)
        apply_product_name(custom_dir, chromium_dir)
    except (OSError, ValueError, KeyError, xml.ParseError) as error:
        sys.exit(f'Custom branding: {error}')
