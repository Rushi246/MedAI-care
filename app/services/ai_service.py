import json
import os
import re
import requests
import logging


def _format_results_for_prompt(results):
    formatted = []
    for item in results:
        test_name = item.get("test_name", "Unknown test")
        result = item.get("result", "Not available")
        reference_range = item.get("reference_range", "Not available")
        formatted.append(f"- {test_name}: {result}. Reference: {reference_range}")
    return "\n".join(formatted)

# module logger
logger = logging.getLogger(__name__)


def _has_numeric_report_values(results):
    for item in results:
        value = item.get("result")
        if value and value != "Pending review":
            return True
    return False


def _extract_json_response(text):
    if isinstance(text, (dict, list)):
        return text
    if not text:
        return None
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"(\[.*\]|\{.*\})", text, re.S)
        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                return None
    return None


def _build_cbc_extraction_prompt(document_text):
    return [
        {
            "role": "system",
            "content": (
                "You are a precise document data extractor. Your ONLY job is to extract data exactly as it appears "
                "in the provided document text. Do not use any outside knowledge, training data, or assumptions. "
                "Do not correct, standardize, or infer any values, units, or reference ranges. "
                "If a field is missing or unclear, use the exact text 'not found'. "
                "Output only valid JSON matching the schema: {\"tests\": [{\"test_name\": \"string, exactly as written\", \"result\": \"string, exactly as written including units\", \"reference_range\": \"string, exactly as written\"}]}. "
                "Do not include any extra fields, comments, or explanation."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Extract data from the following report text exactly as written:\n\n{document_text}\n\n"
                "The document text above is the source of truth. Do not add or change values, units, or reference ranges."
            ),
        },
    ]


def _validate_extracted_rows(rows):
    validated = []
    for row in rows:
        test_name = str(row.get("test_name", "")).strip() if row.get("test_name") is not None else ""
        result = str(row.get("result", "")).strip() if row.get("result") is not None else ""
        reference_range = str(row.get("reference_range", "")).strip() if row.get("reference_range") is not None else ""
        if not result or result.lower() == "not found" or not reference_range or reference_range.lower() == "not found":
            validated.append({
                "test_name": test_name or "not found",
                "result": result or "not found",
                "reference_range": reference_range or "not found",
                "valid": False,
            })
        else:
            validated.append({
                "test_name": test_name,
                "result": result,
                "reference_range": reference_range,
                "valid": True,
            })
    return validated


def extract_cbc_report_with_groq(document_text):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None

    messages = _build_cbc_extraction_prompt(document_text)
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "messages": messages,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "max_tokens": 800,
            },
            timeout=20,
        )
        if response.ok:
            response_data = response.json()
            tests = []
            if isinstance(response_data, dict):
                choices = response_data.get("choices")
                if choices and isinstance(choices, list):
                    message = choices[0].get("message", {})
                    if isinstance(message, dict):
                        content = message.get("content")
                    else:
                        content = message
                else:
                    content = response_data
            else:
                content = response_data

            parsed = _extract_json_response(content)
            if isinstance(parsed, dict) and "tests" in parsed and isinstance(parsed["tests"], list):
                tests = parsed["tests"]
            elif isinstance(parsed, list):
                tests = parsed
            return _validate_extracted_rows(tests)
    except Exception:
        pass

    return None


def _build_recommendation_prompt(results_text, user_profile, recommendation_type):
    if recommendation_type == "diet":
        return [
            {
                "role": "system",
                "content": (
                    "You are an AI diet advisor for a patient-facing wellness application. "
                    "Use evidence-based medical nutrition knowledge, focus on the patient's lab findings, and keep recommendations simple and safe. "
                    "Do not diagnose the patient."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Lab results:\n{results_text}\n\n"
                    f"User profile: {user_profile}\n\n"
                    "Based on the lab results, suggest up to 5 diet recommendations. "
                    "For each recommendation, provide a short title and explain why this suggestion matches the reported findings. "
                    "Return only valid JSON in the following format: [\n  {\"meal_type\": \"Breakfast\", \"title\": \"...\", \"description\": \"...\"},\n  ...\n]. "
                    "Keep the guidance short and patient-friendly. "
                    "If lab values are not clear or available, return an empty JSON array."
                ),
            },
        ]
    return [
        {
            "role": "system",
            "content": (
                "You are an AI exercise advisor for a patient-facing wellness application. "
                "Use evidence-based exercise and movement guidance, focus on the patient's lab findings, and keep suggestions simple and safe. "
                "Do not diagnose the patient."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Lab results:\n{results_text}\n\n"
                f"User profile: {user_profile}\n\n"
                "Based on the lab results, suggest up to 5 exercise recommendations. "
                "For each recommendation, provide a short activity name, duration, and explain why this activity matches the reported findings. "
                "Return only valid JSON in the following format: [\n  {\"activity\": \"Walking\", \"description\": \"...\", \"duration\": \"...\"},\n  ...\n]. "
                "Keep the guidance short and patient-friendly. "
                "If lab values are not clear or available, return an empty JSON array."
            ),
        },
    ]


def _parse_recommendation_response(response_text, fallback_key):
    parsed = _extract_json_response(response_text)
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict):
        return [parsed]
    if response_text:
        return [{fallback_key: "Personalized suggestion", "description": response_text.strip(), "duration": "15 min"}]
    return []


def _generate_recommendations(results, user_profile, recommendation_type, raw_report_text=None):
    if not _has_numeric_report_values(results):
        return []

    results_text = _format_results_for_prompt(results)
    if raw_report_text:
        results_text = f"Parsed lab results:\n{results_text}\n\nRaw report text:\n{raw_report_text.strip()}"
    messages = _build_recommendation_prompt(results_text, user_profile, recommendation_type)
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "messages": messages,
                "temperature": 0.4,
                "max_tokens": 500,
            },
            timeout=20,
        )
        if response.ok:
            text = response.json()["choices"][0]["message"]["content"]
            fallback_key = "title" if recommendation_type == "diet" else "activity"
            return _parse_recommendation_response(text, fallback_key)
    except Exception:
        pass

    return []


def generate_ai_summary(results, user_profile, raw_report_text=None):
    results_text = _format_results_for_prompt(results)
    if raw_report_text:
        results_text = f"Parsed lab results:\n{results_text}\n\nRaw report text:\n{raw_report_text.strip()}"
    include_recommendations = _has_numeric_report_values(results)
    if os.getenv("GROQ_API_KEY"):
        prompt = [
            {
                "role": "system",
                "content": (
                    "You are a professional medical report assistant for a patient-facing application. "
                    "Write the summary in clear, respectful language that a general adult reader can understand. "
                    "Use a clean, structured format with headings and bullet points. "
                    "Do not diagnose or offer definitive medical conclusions. "
                    "Always include a clinician review disclaimer and encourage the user to seek qualified medical advice."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Lab results:\n{results_text}\n\n"
                    f"User profile: {user_profile}\n\n"
                    "Review each lab finding and determine whether it is within, below, or above the stated reference range. "
                    "Write the response in this fixed structure:\n"
                    "**AI Health Report Summary**\n"
                    "**Overall Status:** Use one of: 🟢 Normal, 🟡 Borderline, 🔴 Abnormal, or ⚪ Needs Review.\n"
                    "Then write a short paragraph on the report and the key finding.\n"
                    "**Interpretation**\n"
                    "Provide 2 to 4 short bullet points that explain the main result(s) in simple language.\n"
                    "**Key Findings**\n"
                    "List each important test as a bullet with the test name, value, and whether it is normal or abnormal.\n"
                    "**Recommendation**\n"
                    "Give 1 to 2 brief, safe recommendations such as follow-up care, hydration, diet, exercise, or clinician review.\n"
                    "**Disclaimer**\n"
                    "End with a short statement that the AI summary is informational only and not a diagnosis.\n"
                    "Keep the content calm, simple, and easy to understand. "
                    "If any values are unclear or missing, say the report requires clinician review and do not speculate."
                ),
            },
        ]
        try:
            response = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                    "messages": prompt,
                    "temperature": 0.35,
                    "max_tokens": 500,
                },
                timeout=20,
            )
            if response.ok:
                return response.json()["choices"][0]["message"]["content"]
        except Exception:
            pass

    return (
        "AI review: The uploaded report has been analyzed, but the values could not be extracted reliably. "
        "The summary below is informational only and should not be relied upon as a diagnosis. "
        "Please share the original report with a qualified healthcare professional for clinical interpretation. "
        "Maintain hydration, follow a balanced diet, and keep any scheduled medical appointments."
    )


def generate_diet_recommendations(results, user_profile, raw_report_text=None):
    return _generate_recommendations(results, user_profile, "diet", raw_report_text=raw_report_text)


def generate_exercise_recommendations(results, user_profile, raw_report_text=None):
    return _generate_recommendations(results, user_profile, "exercise", raw_report_text=raw_report_text)


def _format_extracted_results_for_prompt(results):
    if not results:
        return "No extracted lab results are available."

    lines = []
    for item in results:
        test_name = item.get("test_name", "Unknown test")
        result = item.get("result", "Not available")
        unit = item.get("unit", "")
        reference = item.get("reference_range", "No reference range")
        line = f"- {test_name}: {result} {unit}. Reference: {reference}".strip()
        lines.append(line)
    return "\n".join(lines)


def _format_recommendations_for_prompt(items, rec_type):
    if not items:
        return f"No {rec_type} recommendations available."

    lines = []
    for item in items:
        if isinstance(item, dict):
            if rec_type == "diet":
                lines.append(f"- {item.get('meal_type', 'General')}: {item.get('title', '')} — {item.get('description', '')}".strip())
            else:
                lines.append(f"- {item.get('activity', 'Exercise')} ({item.get('duration', '')}): {item.get('description', '')}".strip())
        else:
            if rec_type == "diet":
                lines.append(f"- {getattr(item, 'meal_type', 'General')}: {getattr(item, 'title', '')} — {getattr(item, 'description', '')}".strip())
            else:
                lines.append(f"- {getattr(item, 'activity', 'Exercise')} ({getattr(item, 'duration', '')}): {getattr(item, 'description', '')}".strip())
    return "\n".join(lines)


def _format_chat_history_for_prompt(chat_history, limit=12):
    if not chat_history:
        return "No previous conversation."

    lines = []
    for entry in chat_history[-limit:]:
        if isinstance(entry, dict):
            role = entry.get("role", "user")
            message = entry.get("message", "")
        else:
            role = getattr(entry, "role", "user")
            message = getattr(entry, "message", "")

        if message:
            lines.append(f"- {role.title()}: {message}")
    return "\n".join(lines) if lines else "No previous conversation."


def _format_report_history_for_prompt(report_history):
    if not report_history:
        return "No uploaded report history available."

    lines = []
    for entry in report_history:
        if isinstance(entry, dict):
            uploaded_at = entry.get("uploaded_at") or "Unknown date"
            report_name = entry.get("report_name") or "Uploaded report"
            ai_summary = entry.get("ai_summary") or ""
            extracted_results = entry.get("extracted_results") or []
        else:
            uploaded_at = getattr(entry, "uploaded_at", None)
            if uploaded_at and hasattr(uploaded_at, "strftime"):
                uploaded_at = uploaded_at.strftime("%Y-%m-%d")
            else:
                uploaded_at = uploaded_at or "Unknown date"
            report_name = getattr(entry, "report_name", None) or getattr(entry, "original_filename", None) or "Uploaded report"
            ai_summary = getattr(entry, "ai_summary", "") or ""
            extracted_results = getattr(entry, "extracted_results", []) or []

        line_parts = [f"- {uploaded_at} | {report_name}"]
        if ai_summary:
            line_parts.append(f"Summary: {ai_summary}")
        if extracted_results:
            result_lines = []
            for item in extracted_results:
                if isinstance(item, dict):
                    test_name = item.get("test_name", "Unknown test")
                    result = item.get("result", "")
                    reference_range = item.get("reference_range", "")
                else:
                    test_name = getattr(item, "test_name", "Unknown test")
                    result = getattr(item, "result", "")
                    reference_range = getattr(item, "reference_range", "")
                if test_name and result:
                    result_lines.append(f"  - {test_name}: {result}; Reference: {reference_range}")
            if result_lines:
                line_parts.append("Results:\n" + "\n".join(result_lines))
        lines.append("\n".join(line_parts))

    return "\n\n".join(lines) if lines else "No uploaded report history available."


def _is_greeting(question_text):
    normalized = (question_text or "").strip().lower()
    if not normalized:
        return False
    greetings = {
        "hi", "hello", "hey", "hii", "hey there", "hi there", "hello there", "hola", "namaste", "good morning", "good afternoon", "good evening"
    }
    return normalized in greetings or normalized.startswith(tuple(greetings))


def _detect_symptom_query(question_text):
    """Return True if the user's message looks like they're describing symptoms or being sick."""
    if not question_text:
        return False
    q = question_text.strip().lower()
    patterns = [
        "i am sick", "i'm sick", "i feel sick", "i feel unwell", "i have a fever", "i have fever",
        "i have been feeling", "i've been feeling", "i feel", "i am unwell", "i'm unwell",
        "i have a cough", "i have a cold", "i have a cold", "i feel dizzy", "i have vomiting", "i am vomiting",
        "i have nausea", "i feel nauseous", "i have pain", "i am in pain", "it hurts",
        "i have a sore throat", "my throat", "shortness of breath", "difficulty breathing",
        "chest pain", "severe pain", "high temperature", "high fever",
        "suffer", "suffering", "suffering from", "i am suffering", "i'm suffering", "i am getting cold", "i'm getting cold"
    ]
    for p in patterns:
        if p in q:
            return True
    # also treat short symptom-only messages like "sick" or "fever" as symptom queries
    tokens = q.split()
    if any(t in {"sick", "fever", "cough", "cold", "flu", "vomit", "nausea", "dizzy"} for t in tokens):
        return True
    return False


def _build_local_symptom_reply(question_text):
    """Return a warm, short symptom reply with simple questions and practical help steps."""
    return (
        "I'm sorry you're not feeling well.\n\n"
        "Based on what you've shared, it may be helpful to ask a few simple questions:\n"
        "• Do you have a fever?\n"
        "• Are you coughing?\n"
        "• Do you have a sore throat or runny nose?\n\n"
        "What you can do now:\n"
        "• Drink plenty of fluids.\n"
        "• Get enough rest.\n"
        "• Eat nutritious meals.\n"
        "• Use warm salt-water gargles if your throat hurts.\n\n"
        "Seek medical attention immediately if you develop:\n"
        "• Difficulty breathing\n"
        "• Chest pain\n"
        "• Confusion\n"
        "• A high fever that persists or symptoms that rapidly worsen\n\n"
        "This information is for general guidance and is not a medical diagnosis."
    )


def _build_report_fallback_response(question_text, latest_summary, extracted_results, report_history):
    summary_text = (latest_summary or "").strip() or "No recent report summary is available yet."
    report_hint = ""

    if report_history:
        latest_report_entry = None
        for item in report_history:
            if isinstance(item, dict):
                if item.get("extracted_results") or item.get("ai_summary"):
                    latest_report_entry = item
                    break
            elif getattr(item, "extracted_results", None) or getattr(item, "ai_summary", None):
                latest_report_entry = item
                break

        if latest_report_entry:
            if isinstance(latest_report_entry, dict):
                report_title = latest_report_entry.get("report_name") or "your latest uploaded report"
                extracted_items = latest_report_entry.get("extracted_results", []) or []
                ai_summary = latest_report_entry.get("ai_summary", "") or ""
            else:
                report_title = getattr(latest_report_entry, "report_name", None) or "your latest uploaded report"
                extracted_items = getattr(latest_report_entry, "extracted_results", []) or []
                ai_summary = getattr(latest_report_entry, "ai_summary", "") or ""

            if extracted_items:
                first_item = extracted_items[0] if isinstance(extracted_items, list) else None
                if isinstance(first_item, dict):
                    report_value = first_item.get("result", "")
                    report_test = first_item.get("test_name", "")
                else:
                    report_value = getattr(first_item, "result", "")
                    report_test = getattr(first_item, "test_name", "")

                if report_value and report_test:
                    report_hint = f" Your latest report {report_title} shows {report_test} at {report_value}."
                elif ai_summary:
                    report_hint = f" Your latest report {report_title} is available for reference."
            elif ai_summary:
                report_hint = f" Your latest report {report_title} is available for reference."

    if extracted_results and not report_hint:
        sample_items = []
        for item in extracted_results[:3]:
            if isinstance(item, dict):
                test_name = item.get("test_name")
                result = item.get("result")
                if test_name and result:
                    sample_items.append(f"{test_name} = {result}")
                elif test_name:
                    sample_items.append(test_name)
        if sample_items:
            report_hint = f" Your uploaded report includes {', '.join(sample_items)}."

    return (
        f"I can answer from your uploaded report data. Based on the latest report context: {summary_text[:220]}."
        f"{report_hint} "
        "If you want a fuller explanation, add a GROQ API key so I can respond in a more conversational way."
    )


def _is_medical_query(question_text, extracted_results=None, latest_summary=None):
    if not question_text:
        return False

    q = (question_text or "").strip().lower()
    if not q:
        return False

    if _is_greeting(q):
        return False

    symptom_like = _detect_symptom_query(q)
    if symptom_like:
        return True

    health_keywords = [
        "blood pressure", "blood sugar", "cholesterol", "glucose", "lab", "report", "result", "results",
        "medicine", "medication", "medicines", "symptom", "symptoms", "health", "condition",
        "diagnosis", "doctor", "clinic", "hospital", "my report", "my result", "my lab",
        "my blood", "my sugar", "my pressure", "my medicine", "my medication"
    ]
    if any(keyword in q for keyword in health_keywords):
        return True

    if extracted_results or (latest_summary or "").strip():
        if any(token in q for token in ["my", "about", "what", "why", "how"]):
            return True

    return False


def _sanitize_plain_text_response(text):
    if not text:
        return text

    cleaned = text.strip()
    cleaned = re.sub(r"\*\*(.*?)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.M)
    cleaned = re.sub(r"^\s*[-*]\s+", "", cleaned, flags=re.M)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = cleaned.replace("**", "")
    cleaned = cleaned.replace("##", "")
    cleaned = cleaned.replace("\t", " ")
    return cleaned.strip()


def _trim_to_complete_sentence(text, max_words=120):
    if not text:
        return text

    words = text.split()
    if len(words) <= max_words:
        return text.rstrip()

    sentence_end = max(
        text[:max_words * 6].rfind("."),
        text[:max_words * 6].rfind("!"),
        text[:max_words * 6].rfind("?"),
    )
    if sentence_end > 0:
        return text[:sentence_end + 1].rstrip()
    return " ".join(words[:max_words]).rstrip() + "..."


# ------------------------------------------------------------------
# Unified chat response
#
# The model is always given full context — report history, latest
# summary, extracted lab values, diet/exercise recommendations, and
# recent chat history. It decides, per turn, whether the question
# calls for medical detail or is just normal conversation. This
# avoids brittle keyword-based routing and lets the bot move
# naturally between "hey, how's it going" and "what does my ALT
# level mean" in the same conversation.
# ------------------------------------------------------------------

def generate_chat_response(question, user_profile, latest_summary, extracted_results=None,
                            latest_diet=None, latest_exercise=None, chat_history=None,
                            report_history=None):
    question_text = (question or "").strip()
    if not question_text:
        return "Please enter a question so I can help you."

    api_key = os.getenv("GROQ_API_KEY")
    is_medical_query = _is_medical_query(question_text, extracted_results=extracted_results, latest_summary=latest_summary)
    force_medical = _detect_symptom_query(question_text)

    if _is_greeting(question_text) and not force_medical:
        return "Hello! I’m here to help with friendly conversation, general wellness questions, and your reports. Ask me anything, and I’ll respond naturally."

    if not api_key:
        if force_medical:
            return _build_local_symptom_reply(question_text)
        if is_medical_query and (extracted_results or (latest_summary or "").strip()):
            return _build_report_fallback_response(question_text, latest_summary, extracted_results, report_history)
        return (
            "Hello! I’m here to help with friendly conversation and general wellness questions. "
            "If you want, ask me about everyday topics, blood pressure, blood sugar, diet, exercise, or your uploaded reports."
        )

    extracted_text = _format_extracted_results_for_prompt(extracted_results or [])
    diet_text = _format_recommendations_for_prompt(latest_diet or [], "diet")
    exercise_text = _format_recommendations_for_prompt(latest_exercise or [], "exercise")
    history_text = _format_chat_history_for_prompt(chat_history or [])
    report_history_text = _format_report_history_for_prompt(report_history or [])

    system_prompt = (
        "You are a professional healthcare assistant in a hospital patient portal. "
        "Respond in clear, compassionate, plain text. Keep replies short and easy for patients to read.\n\n"
        "If the user asks about THEIR health, medical details, blood pressure, blood sugar, labs, medications, diet, exercise, or uploaded reports, use the medical context provided only when relevant. "
        "For these questions, follow these rules strictly.\n"
        "   - Answer only from the medical context provided below.\n"
        "   - Do not invent values, labels, or interpretations that are not present in the data.\n"
        "   - Do not use outside knowledge for health questions; rely only on the medical context provided.\n"
        "   - If the requested information is not available, say clearly: \"I don't see that information in your uploaded reports.\"\n"
        "   - Compare previous reports only when the user asks for a comparison.\n"
        "   - For diagnosis or treatment decisions, recommend consulting a healthcare professional. Never present your answer as a diagnosis.\n\n"
        "NON-health question: For general conversation, reply naturally and do not mention medical reports unless the user asks.\n\n"
        "For symptom related questions, follow this structure:\n"
        "Summary: one short empathetic sentence and one brief explanation in one or two sentences.\n"
        "Questions: ask only the two or three most important follow-up questions.\n"
        "What you can do: give three or four practical self-care tips.\n"
        "Seek medical care if: mention only the most important warning signs.\n"
        "End with a short disclaimer.\n\n"
        "Do not use Markdown. Do not use bullets, bold, headings with hashes, or symbols like *, -, or **. "
        "Use simple plain text sections with short sentences. Keep the reply under 120 words unless the user asks for more detail."
    )

    if is_medical_query:
        user_message = (
            f"User's current message: {question_text}\n\n"
            f"Previous conversation:\n{history_text}\n\n"
            "Use the medical context only if it is relevant to the question."
        )
        if force_medical:
            user_message += (
                "\n\nThe user is describing symptoms. Keep the reply very short. "
                "Use the structure Summary, Questions, What you can do, Seek medical care if. "
                "Do not repeat apologies. Do not use Markdown."
            )
        elif extracted_results or latest_summary or report_history:
            user_message += (
                f"\n\nUploaded report history:\n{report_history_text}\n\n"
                f"Latest report summary: {latest_summary or 'Not available'}\n\n"
                f"Extracted lab results:\n{extracted_text}\n\n"
                f"Recent diet recommendations:\n{diet_text}\n\n"
                f"Recent exercise recommendations:\n{exercise_text}\n\n"
                "Answer only from this uploaded report data."
            )
    else:
        user_message = (
            f"User's current message: {question_text}\n\n"
            "This is a general conversation. Reply naturally, warmly, and briefly. Do not mention medical reports unless the user asks."
        )

    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                "temperature": 0.25,
                "max_tokens": 400,
            },
            timeout=20,
        )
        if response.ok:
            raw = response.json()["choices"][0]["message"]["content"]
            logger.debug("GROQ response received (truncated): %s", str(raw)[:300])

            def _clean_chat_response(text, is_medical=False, max_words=120):
                if not text:
                    return text
                cleaned = _sanitize_plain_text_response(text)
                cleaned = re.sub(r"\s+", " ", cleaned)
                cleaned = cleaned.replace("\n", "\n\n")
                low = cleaned.lower()

                if is_medical:
                    if low.startswith("i'm sorry") or low.startswith("sorry"):
                        cleaned = cleaned[cleaned.find(".") + 1:].strip() if "." in cleaned else cleaned
                    if not any(k in low for k in ("summary:", "what you can do", "seek medical care if")):
                        cleaned = "Summary: " + cleaned
                    if not any(k in low for k in ("what you can do", "seek medical care if")):
                        cleaned = cleaned + "\n\nWhat you can do: Rest, drink fluids, and keep monitoring your symptoms."
                    if not any(k in low for k in ("seek medical care if", "seek medical attention")):
                        cleaned = cleaned + "\n\nSeek medical care if: you have trouble breathing, chest pain, confusion, or a very high fever."
                    if "disclaimer" not in low and "not a diagnosis" not in low:
                        cleaned = cleaned + "\n\nThis is general guidance and not a medical diagnosis."

                if not cleaned.endswith((".", "!", "?")):
                    cleaned = cleaned + "."
                return _trim_to_complete_sentence(cleaned, max_words=max_words)

            return _clean_chat_response(raw, is_medical=force_medical or is_medical_query)
    except Exception:
        logger.exception("Error calling GROQ API")
        pass

    if is_medical_query and (extracted_results or (latest_summary or "").strip()):
        return _build_report_fallback_response(question_text, latest_summary, extracted_results, report_history)
    return (
        "I’m here to help with friendly conversation and general wellness questions. Please try again in a moment."
    )


_BRAND_TO_GENERIC = {
    "dolo": "paracetamol",
    "dolo 650": "paracetamol",
    "dolo 650 mg": "paracetamol",
    "crocin": "paracetamol",
    "disprin": "aspirin",
    "brufen": "ibuprofen",
    "ibrufen": "ibuprofen",
    "combiflam": "ibuprofen/paracetamol",
    "cetor": "cetirizine",
    "avomine": "promethazine",
    "zifi": "cefuroxime",
    "amoxil": "amoxicillin",
    "augmentin": "amoxicillin/clavulanate",
}

_KNOWN_MEDICINE_PURPOSES = {
    "paracetamol": "Used to relieve mild to moderate pain and reduce fever.",
    "aspirin": "Used to relieve pain, reduce fever, and lower inflammation.",
    "ibuprofen": "Used to reduce pain, fever, and inflammation.",
    "cetirizine": "Used to relieve allergy symptoms such as sneezing and itching.",
    "amoxicillin": "Used to treat bacterial infections.",
    "amoxicillin/clavulanate": "Used to treat bacterial infections, especially those resistant to amoxicillin alone.",
}


def _normalize_medicine_name(name: str):
    if not name:
        return "", ""
    cleaned = name.strip().lower()
    cleaned = re.sub(r"[^a-z0-9\s/+-]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    generic = _BRAND_TO_GENERIC.get(cleaned, cleaned)
    return cleaned, generic


def fetch_medicine_purpose(name: str):
    """Return a short, plain-language purpose/indication for a medicine name using GROQ."""
    api_key = os.getenv("GROQ_API_KEY")
    if not name:
        return None

    raw_name, generic_name = _normalize_medicine_name(name)
    if generic_name in _KNOWN_MEDICINE_PURPOSES:
        known_purpose = _KNOWN_MEDICINE_PURPOSES[generic_name]
        if raw_name != generic_name:
            return f"{raw_name.title()} is a brand name for {generic_name}, which is {known_purpose.lower()}"
        return known_purpose

    if not api_key:
        return None

    brand_note = ""
    if raw_name != generic_name:
        brand_note = (
            f"The user entered the brand name '{name}', which is commonly used for '{generic_name}'. "
            "Answer based on the generic active ingredient when possible. "
        )

    prompt = [
        {
            "role": "system",
            "content": (
                "You are a concise medical assistant. Provide a single short plain-language sentence describing the typical purpose or indication for a medicine name. "
                "If the input is a brand name, recognize the generic active ingredient and mention it briefly. If unknown, reply 'Not available.'"
            ),
        },
        {
            "role": "user",
            "content": (
                f"{brand_note}What is the typical purpose or common use of the medicine named '{name}'? "
                "Give one concise sentence and one brief usage note if applicable. "
                "If the brand name maps to a generic medicine, include the generic ingredient in the answer."
            ),
        },
    ]
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"),
                "messages": prompt,
                "temperature": 0.2,
                "max_tokens": 120,
            },
            timeout=12,
        )
        if response.ok:
            return response.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        pass
    return None