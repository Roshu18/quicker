import unittest
from unittest import mock

from quicker.adapters import software_catalog
from quicker.adapters.software_catalog import EntryPoint, search_catalog

SAMPLE_CATALOG = (
    EntryPoint("com", "Excel.Application"), EntryPoint("com", "Word.Application"),
    EntryPoint("url", "ms-settings:"), EntryPoint("cli", "excelcnv"), EntryPoint("app", "excel.exe"),
)


class SoftwareCatalogTest(unittest.TestCase):
    def test_search_matches_all_words_case_insensitively(self) -> None:
        with mock.patch.object(software_catalog, "build_catalog", return_value=SAMPLE_CATALOG):
            self.assertEqual(search_catalog(["EXCEL", "application"], 10), [EntryPoint("com", "Excel.Application")])

    def test_kind_word_filters_by_kind(self) -> None:
        with mock.patch.object(software_catalog, "build_catalog", return_value=SAMPLE_CATALOG):
            self.assertEqual([entry.kind for entry in search_catalog(["excel", "cli"], 10)], ["cli"])

    def test_limit_caps_results(self) -> None:
        with mock.patch.object(software_catalog, "build_catalog", return_value=SAMPLE_CATALOG):
            self.assertEqual(len(search_catalog(["e"], 2)), 2)


if __name__ == "__main__":
    unittest.main()
