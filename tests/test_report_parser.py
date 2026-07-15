import unittest

from app.services.report_parser import parse_extracted_results


class ReportParserTests(unittest.TestCase):
    def test_parse_extracted_results_uses_line_context(self):
        text = (
            "TEST RESULT REFERENCE RANGE\n"
            "Hemoglobin 14.2 g/dL 13.8-17.2 g/dL\n"
            "WBC 14.2 x10^9/L 4.5-11.0 x10^9/L\n"
            "RBC 14.2 x10^12/L 4.7-6.1 x10^12/L\n"
            "Platelets 14.2 x10^9/L 150-450 x10^9/L\n"
        )
        results = parse_extracted_results(text)
        self.assertEqual(results[0]["test_name"], "Hemoglobin")
        self.assertEqual(results[0]["result"], "14.2 g/dL")
        self.assertEqual(results[1]["test_name"], "WBC")
        self.assertEqual(results[1]["result"], "14.2 x10^9/L")
        self.assertEqual(results[2]["result"], "14.2 x10^12/L")
        self.assertEqual(results[3]["result"], "14.2 x10^9/L")

    def test_parse_extracted_results_handles_ocr_noise_and_table_headers(self):
        text = (
            "TEST RESULT REFERENCE RANGE\n"
            "Hemoglobin 14.2 g/dl 13.8-17.2 g/dL\n"
            "WBC 14.2 x10^9/l 4.5-11.0 x10^9/L\n"
            "RBC 14.2 x10^12/l 4.7-6.1 x10^12/L\n"
            "Platelets 14.2 x10^9/l 150-450 x10^9/L\n"
        )
        results = parse_extracted_results(text)
        self.assertEqual(results[0]["result"], "14.2 g/dL")
        self.assertEqual(results[1]["result"], "14.2 x10^9/L")
        self.assertEqual(results[2]["result"], "14.2 x10^12/L")
        self.assertEqual(results[3]["result"], "14.2 x10^9/L")

    def test_parse_extracted_results_infers_unit_from_reference_range(self):
        text = (
            "TEST RESULT REFERENCE RANGE\n"
            "Platelets 250 150-450 x10^9/L\n"
        )
        results = parse_extracted_results(text)
        self.assertEqual(results[0]["test_name"], "Platelets")
        self.assertEqual(results[0]["result"], "250 x10^9/L")
        self.assertEqual(results[0]["unit"], "x10^9/L")


if __name__ == "__main__":
    unittest.main()
