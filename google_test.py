import time
from google_images_download import google_images_download
from sql import read_Data_Img
from text_utils import strip_diacritics


def main():
	records = read_Data_Img(1, "Autor", "Tytuł", "Wydawnictwo", "Rok_wydania")
	if not records:
		print("Brak rekordów z read_Data_Img.")
		return

	sample = records[:5]
	downloader = google_images_download.googleimagesdownload()

	for idx, row in enumerate(sample, start=1):
		base_row = row[:2] if len(row) >= 2 else row
		raw_q = " ".join(str(p) for p in base_row if p is not None and str(p).strip())
		keyword = " ".join(strip_diacritics(raw_q).split())

		print(f"\n[{idx}/{len(sample)}] Start dla: '{keyword}'", flush=True)
		if not keyword:
			print("Pominięto (puste zapytanie).", flush=True)
			continue

		arguments = {
			"keywords": keyword,
			"limit": 1,
			"print_urls": True,
			"no_download": False,
		}

		t0 = time.perf_counter()
		try:
			result = downloader.download(arguments)
			elapsed = time.perf_counter() - t0
			print(f"[{idx}/{len(sample)}] Koniec po {elapsed:.2f} s | Wynik: {result}", flush=True)
		except Exception as exc:
			elapsed = time.perf_counter() - t0
			print(f"[{idx}/{len(sample)}] Wyjątek po {elapsed:.2f} s ({type(exc).__name__}): {exc}", flush=True)


if __name__ == "__main__":
	main()