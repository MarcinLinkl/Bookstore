import time
import urllib.parse
import requests
from sql import read_Data_Img
from text_utils import strip_diacritics


def main():
	records = read_Data_Img(1, "Autor", "Tytuł", "Wydawnictwo", "Rok_wydania")
	if not records:
		print("Brak rekordów z read_Data_Img.")
		return

	sample = records[:5]
	headers = {"User-Agent": "BookstoreTest/1.0"}

	with requests.Session() as session:
		for idx, row in enumerate(sample, start=1):
			author = strip_diacritics(str(row[0] or "")).strip()
			title = strip_diacritics(str(row[1] or "")).strip()
			query = " ".join(f"{author} {title}".split())

			t0 = time.perf_counter()
			url = (
				"https://openlibrary.org/search.json?q="
				+ urllib.parse.quote_plus(query)
				+ "&limit=3"
			)
			try:
				resp = session.get(url, headers=headers, timeout=6)
				resp.raise_for_status()
				docs = resp.json().get("docs") or []
				cover_ids = [d.get("cover_i") for d in docs if d.get("cover_i")]
				elapsed = time.perf_counter() - t0
				if cover_ids:
					img_url = f"https://covers.openlibrary.org/b/id/{cover_ids[0]}-L.jpg"
					print(f"[{idx}/5] {elapsed:.2f}s | ZNALEZIONO: {img_url} | '{query}'")
				else:
					titles_found = [d.get("title") for d in docs[:2]]
					print(f"[{idx}/5] {elapsed:.2f}s | BRAK cover_i (docs={len(docs)}, tytuły={titles_found}) | '{query}'")
			except Exception as exc:
				elapsed = time.perf_counter() - t0
				print(f"[{idx}/5] {elapsed:.2f}s | BŁĄD ({type(exc).__name__}): {exc} | '{query}'")


if __name__ == "__main__":
	main()