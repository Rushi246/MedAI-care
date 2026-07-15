import os
import unittest
from unittest.mock import Mock, patch

from app.services.ai_service import extract_cbc_report_with_groq, generate_ai_summary, generate_chat_response


class GenerateAiSummaryTests(unittest.TestCase):
    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_prompt_includes_healthcare_rules(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Sure"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_chat_response(
                "What does my latest lipid panel mean?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=[{
                    "uploaded_at": "2026-06-12",
                    "report_name": "Lipid Profile",
                    "ai_summary": "LDL cholesterol is above the target range.",
                    "extracted_results": [{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                }],
            )

        payload = mock_post.call_args.kwargs["json"]
        system_prompt = payload["messages"][0]["content"]
        self.assertIn("If the user asks about THEIR health", system_prompt)
        self.assertIn("I don't see that information in your uploaded reports.", system_prompt)
        self.assertIn("consulting a healthcare professional", system_prompt)
        self.assertIn("NON-health question", system_prompt)

    @patch("app.services.ai_service.requests.post")
    def test_generate_ai_summary_includes_raw_report_text_in_prompt(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Summary"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_ai_summary(
                [{"test_name": "Hemoglobin", "result": "13.5", "unit": "g/dL", "reference_range": "12.1-15.1 g/dL"}],
                {"full_name": "Test User"},
                raw_report_text="Hemoglobin 13.5 g/dL",
            )

        payload = mock_post.call_args.kwargs["json"]
        content = payload["messages"][1]["content"]
        self.assertIn("Raw report text", content)
        self.assertIn("Hemoglobin 13.5 g/dL", content)
        self.assertIn("AI Health Report Summary", content)
        self.assertIn("Overall Status", content)
        self.assertIn("Interpretation", content)
        self.assertIn("Recommendation", content)
        self.assertIn("Disclaimer", content)

    @patch("app.services.ai_service.requests.post")
    def test_generate_ai_summary_prompt_requests_short_plain_language_summary(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Summary"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_ai_summary(
                [{"test_name": "Hemoglobin", "result": "13.5", "unit": "g/dL", "reference_range": "12.1-15.1 g/dL"}],
                {"full_name": "Test User"},
            )

        payload = mock_post.call_args.kwargs["json"]
        content = payload["messages"][1]["content"]
        self.assertIn("fixed structure", content)
        self.assertIn("simple language", content)
        self.assertIn("Key Findings", content)

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_prompt_focuses_on_medical_details_only(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Sure"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_chat_response(
                "What does my latest report mean?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=[{
                    "uploaded_at": "2026-06-12",
                    "report_name": "Lipid Profile",
                    "ai_summary": "LDL cholesterol is above the target range.",
                    "extracted_results": [{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                }],
            )

        payload = mock_post.call_args.kwargs["json"]
        system_prompt = payload["messages"][0]["content"]
        self.assertIn("medical details", system_prompt.lower())
        self.assertIn("uploaded reports", system_prompt.lower())
        self.assertIn("do not use outside knowledge", system_prompt.lower())

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_includes_previous_history(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Sure"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_chat_response(
                "What should I do next?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                chat_history=[{"role": "user", "message": "What did my report say?"}, {"role": "assistant", "message": "Your report is mostly normal."}],
            )

        payload = mock_post.call_args.kwargs["json"]
        content = payload["messages"][1]["content"]
        self.assertIn("Previous conversation", content)
        self.assertIn("What did my report say?", content)
        self.assertIn("Your report is mostly normal.", content)

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_includes_uploaded_report_history_context(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Sure"}}]}
        mock_post.return_value = mock_response

        report_history = [
            {
                "uploaded_at": "2026-06-12",
                "report_name": "Lipid Profile",
                "ai_summary": "LDL cholesterol is 165 mg/dL and above the target range.",
                "extracted_results": [
                    {"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"},
                ],
            }
        ]

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_chat_response(
                "Why is my cholesterol high?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=report_history,
            )

        payload = mock_post.call_args.kwargs["json"]
        content = payload["messages"][1]["content"]
        self.assertIn("Uploaded report history", content)
        self.assertIn("Lipid Profile", content)
        self.assertIn("2026-06-12", content)
        self.assertIn("LDL Cholesterol", content)
        self.assertIn("165 mg/dL", content)

    def test_generate_chat_response_answers_greetings_when_ai_key_is_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            response = generate_chat_response(
                "hello",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
            )

        self.assertIn("Hello", response)
        self.assertIn("reports", response.lower())
        self.assertIn("general wellness", response.lower())

    def test_generate_chat_response_uses_simple_help_for_symptom_messages(self):
        with patch.dict(os.environ, {}, clear=True):
            response = generate_chat_response(
                "I am suffering from fever and body pain",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
            )

        self.assertIn("What you can do now", response)
        self.assertIn("Drink plenty of fluids", response)
        self.assertIn("Seek medical attention immediately", response)

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_keeps_context_for_follow_up_symptom_questions(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {"choices": [{"message": {"content": "Sure"}}]}
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            generate_chat_response(
                "Which medicine should I take?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                chat_history=[
                    {"role": "user", "message": "I got cold"},
                    {"role": "assistant", "message": "I’m sorry you’re not feeling well. Summary: this may be a cold. What you can do: rest and drink fluids."},
                ],
            )

        payload = mock_post.call_args.kwargs["json"]
        content = payload["messages"][1]["content"]
        self.assertIn("Previous conversation", content)
        self.assertIn("I got cold", content)
        self.assertIn("cold", content.lower())
        self.assertIn("Which medicine should I take?", content)

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_treats_greetings_as_general_chat_even_with_api_key(self, mock_post):
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            response = generate_chat_response(
                "hello",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=[{
                    "uploaded_at": "2026-06-12",
                    "report_name": "Lipid Profile",
                    "ai_summary": "LDL cholesterol is above the target range.",
                    "extracted_results": [{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                }],
            )

        self.assertIn("Hello", response)
        self.assertIn("ask me", response.lower())
        mock_post.assert_not_called()

    def test_generate_chat_response_uses_report_context_when_ai_key_is_missing(self):
        with patch.dict(os.environ, {}, clear=True):
            response = generate_chat_response(
                "Why is my cholesterol high?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=[{
                    "uploaded_at": "2026-06-12",
                    "report_name": "Lipid Profile",
                    "ai_summary": "LDL cholesterol is 165 mg/dL and above the target range.",
                    "extracted_results": [{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                }],
            )

        self.assertIn("165 mg/dL", response)
        self.assertIn("report", response.lower())

    @patch("app.services.ai_service.requests.post")
    def test_generate_chat_response_falls_back_to_report_context_when_api_call_fails(self, mock_post):
        mock_post.side_effect = Exception("network error")

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            response = generate_chat_response(
                "Why is my cholesterol high?",
                {"name": "Test User", "blood_group": "O+"},
                "Latest summary: LDL is elevated.",
                extracted_results=[{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                report_history=[{
                    "uploaded_at": "2026-06-12",
                    "report_name": "Lipid Profile",
                    "ai_summary": "LDL cholesterol is 165 mg/dL and above the target range.",
                    "extracted_results": [{"test_name": "LDL Cholesterol", "result": "165 mg/dL", "reference_range": "<100 mg/dL"}],
                }],
            )

        self.assertIn("LDL", response)
        self.assertIn("report", response.lower())
        self.assertNotIn("You asked about", response)

    @patch("app.services.ai_service.requests.post")
    def test_extract_cbc_report_with_groq_posts_strict_prompt_and_validates_rows(self, mock_post):
        mock_response = Mock()
        mock_response.ok = True
        mock_response.json.return_value = {
            "choices": [
                {
                    "message": {
                        "content": {
                            "tests": [
                                {
                                    "test_name": "Hemoglobin",
                                    "result": "14.2 g/dL",
                                    "reference_range": "13.8-17.2 g/dL (male), 12.1-15.1 g/dL (female)"
                                },
                                {
                                    "test_name": "Platelets",
                                    "result": "not found",
                                    "reference_range": "150-450 x10^9/L"
                                }
                            ]
                        }
                    }
                }
            ]
        }
        mock_post.return_value = mock_response

        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}, clear=False):
            rows = extract_cbc_report_with_groq("Platelets 250 150-450 x10^9/L")

        payload = mock_post.call_args.kwargs["json"]
        self.assertEqual(payload["temperature"], 0)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertTrue(any("You are a precise document data extractor" in m.get("content", "") for m in payload["messages"]))
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0]["valid"])
        self.assertFalse(rows[1]["valid"])


if __name__ == "__main__":
    unittest.main()
