import os
from PIL import Image, ImageTk, UnidentifiedImageError
from text_utils import strip_diacritics

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")


def _norm(text: str) -> str:
	# Strip diacritics, lowercase, and collapse whitespace for fuzzy folder matching
	return " ".join(strip_diacritics(str(text or "")).lower().split())


def _first_image_in_dir(folder_path: str):
	# Return the first supported image file in a directory, or None on OS errors
	try:
		files = sorted(os.listdir(folder_path))
	except OSError:
		return None
	for filename in files:
		if filename.lower().endswith(IMAGE_EXTENSIONS):
			return os.path.join(folder_path, filename)
	return None


def find_cover_path(autor: str, tytul: str, base_dir: str = "downloads"):
	if not os.path.isdir(base_dir):
		return None

	author_title = _norm(f"{autor} {tytul}")
	title_only = _norm(tytul)

	# 1. Check exact normalized "Author Title" subfolder first
	exact_dir = os.path.join(base_dir, author_title)
	if os.path.isdir(exact_dir):
		img = _first_image_in_dir(exact_dir)
		if img:
			return img

	# 2. Fall back to prefix or substring matching across downloaded folders
	entries = []
	for name in os.listdir(base_dir):
		full_path = os.path.join(base_dir, name)
		if os.path.isdir(full_path):
			entries.append((_norm(name), full_path))

	for norm_name, full_path in entries:
		if author_title and norm_name.startswith(author_title):
			img = _first_image_in_dir(full_path)
			if img:
				return img

	for norm_name, full_path in entries:
		if title_only and title_only in norm_name:
			img = _first_image_in_dir(full_path)
			if img:
				return img

	return None


def load_cover_photo(
	autor: str,
	tytul: str,
	size=(240, 340),
	base_dir: str = "downloads",
	placeholder_path: str = "image/no_cover.jpg",
):
	cover_path = find_cover_path(autor, tytul, base_dir=base_dir)
	candidates = [p for p in (cover_path, placeholder_path) if p]

	for path in candidates:
		if not os.path.isfile(path):
			continue
		try:
			with Image.open(path) as img:
				# Normalize color mode and resize while preserving aspect ratio
				converted = img.convert("RGB")
				converted.thumbnail(size, Image.Resampling.LANCZOS)
				return ImageTk.PhotoImage(converted), path
		except (OSError, UnidentifiedImageError, ValueError) as exc:
			print(f"Failed to load cover '{path}': {exc}")

	return None, None