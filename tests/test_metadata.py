import unittest

from atlas.metadata import html_to_text, parse_metadata


class MetadataTests(unittest.TestCase):
    def test_html_to_text(self):
        html = "<p>A paragraph.</p><ul><li>One</li><li>Two</li></ul><p>Last.</p>"
        text = html_to_text(html)
        self.assertIn("A paragraph.", text)
        self.assertIn("- One", text)
        self.assertIn("- Two", text)
        self.assertIn("Last.", text)
        self.assertNotIn("<", text)

    def test_parse_metadata(self):
        payload = {
            "summary": "A test application",
            "developer_name": "Example",
            "description": "<p>Long description.</p>",
            "project_license": "GPL-3.0-or-later",
            "metadata": {"flathub::verification::verified": True},
            "urls": {"homepage": "https://example.org"},
            "releases": [
                {
                    "version": "2.0",
                    "description": "<p>New things.</p>",
                }
            ],
            "screenshots": [
                {
                    "sizes": [
                        {
                            "src": "https://example.org/small.png",
                            "width": "800",
                            "scale": "1x",
                        },
                        {
                            "src": "https://example.org/large.png",
                            "width": "1600",
                            "scale": "1x",
                        },
                    ]
                }
            ],
        }
        meta = parse_metadata("org.example.App", payload)
        self.assertEqual(meta.summary, "A test application")
        self.assertEqual(meta.developer, "Example")
        self.assertEqual(meta.version, "2.0")
        self.assertEqual(meta.license, "GPL-3.0-or-later")
        self.assertTrue(meta.verified)
        self.assertEqual(meta.homepage, "https://example.org")
        self.assertIn("New things.", meta.release_notes)
        self.assertEqual(meta.screenshots[0], "https://example.org/small.png")

    def test_missing_homepage_falls_back_to_flathub(self):
        meta = parse_metadata("org.example.App", {})
        self.assertEqual(meta.homepage, "https://flathub.org/apps/org.example.App")
        self.assertFalse(meta.verified)


if __name__ == "__main__":
    unittest.main()
