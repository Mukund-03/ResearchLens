"""Native template-variable scope and verification-link integrity."""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1] / 'supabase' / 'email-templates'


class EmailLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []
        self.images: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == 'a':
            self.hrefs.append(values.get('href') or '')
        if tag == 'img':
            self.images.append(values.get('src') or '')


class TestAuthEmailTemplates(unittest.TestCase):
    def test_action_links_use_native_confirmation_url_without_rebuilding_tokens(self) -> None:
        for filename in ('confirmation.html', 'recovery.html', 'email_change.html'):
            source = (ROOT / filename).read_text(encoding='utf-8')
            parser = EmailLinks()
            parser.feed(source)
            self.assertEqual(parser.hrefs.count('{{ .ConfirmationURL }}'), 2, filename)
            self.assertEqual(set(parser.hrefs), {'{{ .ConfirmationURL }}', '{{ .SiteURL }}'})
            self.assertFalse(parser.images)
            self.assertNotIn('token_hash=', source)
            self.assertNotIn('redirect_to=', source)

    def test_variables_are_only_used_in_their_supported_native_slots(self) -> None:
        expected = {'confirmation.html': {'ConfirmationURL', 'SiteURL'}, 'recovery.html': {'ConfirmationURL', 'SiteURL'},
                    'email_change.html': {'ConfirmationURL', 'SiteURL', 'Email', 'NewEmail'},
                    'password_changed.html': {'SiteURL', 'Email'}, 'email_changed.html': {'SiteURL', 'Email', 'OldEmail'},
                    'identity_linked.html': {'SiteURL', 'Email', 'Provider'}, 'identity_unlinked.html': {'SiteURL', 'Email', 'Provider'}}
        for filename, allowed in expected.items():
            source = (ROOT / filename).read_text(encoding='utf-8')
            variables = set(re.findall(r'\{\{\s*\.(\w+)\s*\}\}', source))
            self.assertEqual(variables, allowed, filename)

    def test_security_notifications_have_no_auth_token_links_and_manifest_matches_files(self) -> None:
        manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(len(manifest['templates']), 7)
        for template in manifest['templates']:
            self.assertTrue((ROOT / template['file']).is_file())
            self.assertIn('ResearchLens', template['subject'])
            if template['file'] in ('confirmation.html', 'recovery.html', 'email_change.html'):
                continue
            parser = EmailLinks()
            parser.feed((ROOT / template['file']).read_text(encoding='utf-8'))
            self.assertEqual(set(parser.hrefs), {'{{ .SiteURL }}'})
