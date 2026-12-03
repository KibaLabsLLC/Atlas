import unittest

from atlas.catalog import (
    CATALOG,
    CATEGORY_LABELS,
    apps_excluding_games,
    apps_in_category,
    category_label,
    editors_picks,
    featured_app,
    search_catalog,
)


class CatalogTests(unittest.TestCase):
    def test_ids_are_unique(self):
        ids = [app.app_id for app in CATALOG]
        self.assertEqual(len(ids), len(set(ids)))

    def test_ids_are_flatpak_references(self):
        for app in CATALOG:
            self.assertGreaterEqual(app.app_id.count("."), 2, app.app_id)

    def test_categories_are_known(self):
        for app in CATALOG:
            self.assertIn(app.category, CATEGORY_LABELS)
            self.assertNotEqual(category_label(app.category), "Application")

    def test_featured_and_picks_exist(self):
        self.assertTrue(featured_app().featured)
        self.assertTrue(editors_picks())
        self.assertTrue(apps_in_category("games"))

    def test_apps_excluding_games(self):
        self.assertTrue(all(app.category != "games" for app in apps_excluding_games()))

    def test_search_finds_apps(self):
        results = search_catalog("gimp", set())
        self.assertTrue(any(app.app_id == "org.gimp.GIMP" for app in results))
        self.assertEqual(search_catalog("   ", set()), [])

    def test_search_includes_uncurated_installed_app(self):
        results = search_catalog("example", {"org.example.Tool"})
        self.assertTrue(any(app.app_id == "org.example.Tool" for app in results))


if __name__ == "__main__":
    unittest.main()
