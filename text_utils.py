from difflib import SequenceMatcher
import re
import unicodedata

try:
	from rapidfuzz import fuzz as _rf_fuzz
except ImportError:
	_rf_fuzz = None


def strip_diacritics(value: str) -> str:
	if not value:
		return ""
	replacements = {
		"ł": "l",
		"Ł": "l",
		"ü": "u",
		"Ü": "u",
		"ö": "o",
		"Ö": "o",
		"ä": "a",
		"Ä": "a",
		"ß": "ss",
	}
	for src, dst in replacements.items():
		value = value.replace(src, dst)

	normalized = unicodedata.normalize("NFKD", value)
	without_marks = "".join(ch for ch in normalized if not unicodedata.combining(ch))
	return without_marks.lower()


def normalize_text(value: str) -> str:
	base = strip_diacritics(value)
	cleaned = re.sub(r"[^\w\s]", " ", base, flags=re.UNICODE)
	return " ".join(cleaned.split())


def similarity_score(a: str, b: str) -> float:
	norm_a = normalize_text(a)
	norm_b = normalize_text(b)

	if not norm_a or not norm_b:
		return 0.0
	if norm_a == norm_b:
		return 100.0

	if _rf_fuzz is not None:
		return float(_rf_fuzz.WRatio(norm_a, norm_b))

	return SequenceMatcher(None, norm_a, norm_b).ratio() * 100.0