import os
import re
from pathlib import Path

try:
    import pdfplumber
except ImportError:  # pragma: no cover
    pdfplumber = None

try:
    import easyocr
except ImportError:  # pragma: no cover
    easyocr = None


KNOWN_TEST_PATTERNS = {
    "Hemoglobin": [r"hemoglobin", r"hb"],
    "WBC": [r"wbc", r"white blood cell", r"white blood cells"],
    "RBC": [r"rbc", r"red blood cell", r"red blood cells"],
    "Platelets": [r"platelet\b", r"platelets"],
    "Blood Sugar": [r"glucose", r"blood sugar", r"sugar"],
    "Cholesterol": [r"cholesterol"],
    "HDL": [r"hdl"],
    "LDL": [r"ldl"],
    "Triglycerides": [r"triglycerides"],
    "Vitamin D": [r"vitamin d", r"vit d"],
    "Vitamin B12": [r"vitamin b12", r"b12"],
    "TSH": [r"tsh"],
}

REFERENCE_RANGES = {
    "Hemoglobin": "13.8-17.2 g/dL (male), 12.1-15.1 g/dL (female)",
    "WBC": "4.5-11.0 x10^9/L",
    "RBC": "4.7-6.1 x10^12/L (male), 4.2-5.4 x10^12/L (female)",
    "Platelets": "150-450 x10^9/L",
    "Blood Sugar": "70-99 mg/dL (fasting)",
    "Cholesterol": "Less than 200 mg/dL",
    "HDL": "40-60 mg/dL",
    "LDL": "Less than 100 mg/dL",
    "Triglycerides": "Less than 150 mg/dL",
    "Vitamin D": "20-50 ng/mL",
    "Vitamin B12": "200-900 pg/mL",
    "TSH": "0.4-4.0 mIU/L",
}


def _normalize_extracted_text(text):
    if not text:
        return text

    normalized = text.replace("×", "x").replace("X", "x")
    normalized = re.sub(r"\bx10\s*[-–]?\s*([0-9])\b", r"x10^\1", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"(?<=\d)\s*[oO]\s*(?=\d)", "0", normalized)
    normalized = re.sub(r"(?<=\d)[lI](?=\D|$)", "1", normalized)
    normalized = re.sub(r"\bmg/dl\b", "mg/dL", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bg/dl\b", "g/dL", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bmmol/l\b", "mmol/L", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bx10\^9/l\b", "x10^9/L", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bx10\^12/l\b", "x10^12/L", normalized, flags=re.IGNORECASE)
    return normalized


def _extract_value_and_unit(text_segment):
    match = re.search(
        r"([0-9]+(?:\.[0-9]+)?(?:\s*[-–]\s*[0-9]+(?:\.[0-9]+)?)?)\s*(mg/dL|mg/dl|g/dL|g/dl|mmol/L|mmol/l|x10\^9/L|x10\^12/L|x10\^6/μL|x10\^6/uL|/μL|/uL|%|ng/mL|ng/ml|pg/mL|pg/ml|mIU/L|mIU/l)?",
        text_segment,
        re.IGNORECASE,
    )
    if match:
        value = match.group(1).strip()
        raw_unit = match.group(2) or ""
        normalized_units = {
            "mg/dl": "mg/dL",
            "g/dl": "g/dL",
            "mmol/l": "mmol/L",
            "x10^9/l": "x10^9/L",
            "x10^12/l": "x10^12/L",
            "x10^6/μl": "x10^6/μL",
            "x10^6/ul": "x10^6/uL",
            "/μl": "/μL",
            "/ul": "/uL",
            "ng/ml": "ng/mL",
            "pg/ml": "pg/mL",
            "miu/l": "mIU/L",
        }
        unit = normalized_units.get(raw_unit.lower(), raw_unit)
        return f"{value} {unit}".strip(), unit
    return None, ""


def _find_nearby_text(full_text, index, window=120):
    start = max(0, index - window)
    end = min(len(full_text), index + window)
    return full_text[start:end]


def _extract_unit_from_line(text_segment):
    match = re.search(
        r"(mg/dL|mg/dl|g/dL|g/dl|mmol/L|mmol/l|x10\^9/L|x10\^12/L|x10\^6/μL|x10\^6/uL|/μL|/uL|ng/mL|ng/ml|pg/mL|pg/ml|mIU/L|mIU/l)",
        text_segment,
        re.IGNORECASE,
    )
    if match:
        normalized_units = {
            "mg/dl": "mg/dL",
            "g/dl": "g/dL",
            "mmol/l": "mmol/L",
            "x10^9/l": "x10^9/L",
            "x10^12/l": "x10^12/L",
            "x10^6/μl": "x10^6/μL",
            "x10^6/ul": "x10^6/uL",
            "/μl": "/μL",
            "/ul": "/uL",
            "ng/ml": "ng/mL",
            "pg/ml": "pg/mL",
            "miu/l": "mIU/L",
        }
        raw_unit = match.group(1)
        return normalized_units.get(raw_unit.lower(), raw_unit)
    return ""


def _infer_unit_from_reference(reference_range):
    return _extract_unit_from_line(reference_range)


def _extract_value_from_line_context(lines, index):
    for offset in (0, 1, -1, 2, -2):
        candidate_index = index + offset
        if 0 <= candidate_index < len(lines):
            value, unit = _extract_value_and_unit(lines[candidate_index])
            if value:
                if unit:
                    return value, unit
                fallback_unit = _extract_unit_from_line(lines[candidate_index])
                if fallback_unit:
                    return value, fallback_unit
    return None, ""


def extract_text(file_path):
    extension = Path(file_path).suffix.lower()
    if extension == ".pdf":
        if pdfplumber is None:
            return ""
        try:
            with pdfplumber.open(file_path) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        except Exception:
            return ""

    if extension in {".png", ".jpg", ".jpeg"}:
        if easyocr is None:
            return ""
        try:
            reader = easyocr.Reader(["en"])
            results = reader.readtext(file_path, detail=0)
            return "\n".join(results)
        except Exception:
            return ""

    return ""


def parse_extracted_results(text):
    cleaned = _normalize_extracted_text(text).lower()
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    results = []
    for label, patterns in KNOWN_TEST_PATTERNS.items():
        for pattern in patterns:
            for index, line in enumerate(lines):
                if re.search(pattern, line):
                    value, unit = _extract_value_from_line_context(lines, index)
                    if not value:
                        value = "Pending review"
                    reference_range = REFERENCE_RANGES.get(label, "Discuss with clinician")
                    if not unit and value != "Pending review":
                        unit = _infer_unit_from_reference(reference_range)
                    if unit and value != "Pending review" and unit not in value:
                        value = f"{value} {unit}"
                    results.append({
                        "test_name": label,
                        "result": value,
                        "unit": unit,
                        "reference_range": reference_range,
                    })
                    break
            else:
                continue
            break
    if not results:
        results.append({
            "test_name": "CBC",
            "result": "Pending review",
            "unit": "",
            "reference_range": "Discuss with clinician",
        })
    return results
