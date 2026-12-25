from difflib import SequenceMatcher
import re
import threading
import time
import unicodedata
import urllib.parse
from tkinter import Button, Canvas, Label, SOLID, Tk, Toplevel, messagebox, ttk

from bs4 import BeautifulSoup
from fake_useragent import UserAgent
from PIL import Image, ImageTk
import requests
from sql import *
try:
	from rapidfuzz import fuzz as _rf_fuzz
except ImportError:
	_rf_fuzz = None
from text_utils import *

import img_scraper
from view import view

ua = UserAgent()

font = ("Comic Sans MS", 60, "bold")
stop_threads = False

AUTHOR_THRESHOLD = 88.0
TITLE_THRESHOLD = 85.0


# Here we are going to scrape the data from the website
def update_window(parent_root=None):
	win = Toplevel(parent_root)
	win.title("Aktualizacja z LubimyCzytać")
	win.geometry("760x460")

	headingLabel = Label(win, text="Gotowe do startu", font=("Arial", 16, "bold"))
	headingLabel.pack(pady=(16, 8))

	my_progress = ttk.Progressbar(win, orient="horizontal", length=620, mode="determinate")
	my_progress.pack(pady=8)

	headingLabel2 = Label(
		win,
		text="Kliknij START, aby rozpocząć pobieranie danych.",
		font=("Arial", 11),
		justify="left",
		anchor="nw",
	)
	headingLabel2.pack(fill="both", expand=True, padx=24, pady=10)

	def stop():
		global stop_threads
		stop_threads = True
		print("Stop Thread")
		win.after(0, lambda: headingLabel.config(text="STOP"))


	# Here is the main function for scraping and updating the database
	def on_start_update():
		# LubimyCzytać często grupuje wielotomowe wydania pod wspólną nazwą,
		# np. zamiast "Dzieła Tom I", "Dzieła Tom II" występuje jedna pozycja
		# "Dzieła. Tom 1-27". Aby zwiększyć szansę znalezienia książki,
		# podczas budowania zapytania usuwamy słowa "Dzieła", "Tom"
		# oraz rzymskie numery tomów (I, II, III, IV itd.).
		# Jeżeli po odfiltrowaniu nie zostanie żadne słowo, wracamy
		# do pełnego oryginalnego tytułu, aby nie wysłać pustego zapytania.
		def check_dziela_tom_nr(word):
			clean_word = word.strip(".,:;!?()[]{}\"'").lower()
			if clean_word in ["dzieła", "dziela", "tom", "tomy"]:
				return True
			elif re.fullmatch(r"[ivxlcdm]+", clean_word):
				return True
			return False

		def fetch_with_retry(session: requests.Session, url: str, params=None, max_retries: int = 3):
			for attempt in range(1, max_retries + 1):
				if stop_threads:
					return None
				# random header for preventing from blocking ip
				headers = {"user-agent": ua.random}
				response = session.get(url, params=params, headers=headers, timeout=15)
				# if status of request is 429 we are waiting
				if response.status_code == 429:
					wait_time = 30 * attempt
					print(
						f"Too Many Requests (429)\n"
						f"Czekam {wait_time} sekund... (próba {attempt}/{max_retries})"
					)
					for _ in range(wait_time):
						if stop_threads:
							return None
						time.sleep(1)
					continue
				return response
			return None

		def set_status(text: str):
			win.after(0, lambda t=text: headingLabel.config(text=t))

		def set_log(text: str):
			win.after(0, lambda t=text: headingLabel2.config(text=t))

		def set_progress(value: float):
			win.after(0, lambda v=value: my_progress.configure(value=v))

		def run_update_worker():
			global stop_threads
			stop_threads = False
			win.after(0, lambda: btn_start.config(state="disabled"))

			try:
				nr_of_record = 0
				records = readData(False, "Autor", "Tytuł")
				text_label = ""

				if not records or len(records) == 0:
					set_status("Wszystko jest pobrane")
					return

				with requests.Session() as session:
					for record in records:
						print(record)
						nr_of_record += 1
						if stop_threads:
							set_status("STOP")
							break

						# Twardy reset zmiennych na początku każdej iteracji
						title = None
						title_link = ""
						autor = None
						autor_link = ""
						stars = "0"
						allRating = "0"
						readers = "0"
						reviews = "0"
						category = ""
						desc = ""

						author_db = (record[0] or "").strip()
						title_db = (record[1] or "").strip()

						set_status(f"START {nr_of_record}/{len(records)}")

						# root query for searching books
						new_query = "https://lubimyczytac.pl/szukaj/ksiazki?phrase="

						words = []

						for word in title_db.split():
							if not check_dziela_tom_nr(word):
								words.append(word)

						# jeśli odfiltrowaliśmy wszystko (np. "Dzieła Tom I")
						# wracamy do oryginalnego tytułu
						if not words:
							words = title_db.split()

						phrase = " ".join(words)
						new_query += urllib.parse.quote_plus(phrase)

						print(new_query)

						# here is query for searching book by title and author from lubimyczytać
						print("Here we are searching for a book by title and author")
						print("query: ", new_query)

						# requesting page with query
						page = fetch_with_retry(
							session,
							"https://lubimyczytac.pl/szukaj/ksiazki",
							params={"phrase": phrase},
						)
						if stop_threads:
							set_status("STOP")
							break

						if page is None:
							print(f"Pominięto po wyczerpaniu prób (429): {record}")
							set_progress((nr_of_record / len(records)) * 100)
							continue

						# if status of request is ok we are searching
						if page.status_code == 200:
							# parsing page with BeautifulSoup and getting data from search page
							soup = BeautifulSoup(page.content, "html.parser")
							cards = soup.select("div.book-card")

							if not cards:
								print(f"Nie znaleziono książki dla: {record}")
								set_progress((nr_of_record / len(records)) * 100)
								continue

							best_match = None
							best_debug_candidates = []

							for card in cards:
								book = card.select_one("a.book-card__title")
								author_tags = card.select("div.book-card__author a")

								if not book or not author_tags:
									continue

								candidate_title = book.get_text(strip=True)
								candidate_title_link = (book.get("href") or "").strip()

								if not candidate_title or not candidate_title_link:
									continue

								t_score = similarity_score(candidate_title, title_db)

								best_author_tag = None
								best_a_score = 0.0
								for a_tag in author_tags:
									candidate_author = a_tag.get_text(strip=True)
									a_score = similarity_score(candidate_author, author_db)
									if a_score > best_a_score:
										best_a_score = a_score
										best_author_tag = a_tag

								if best_author_tag is not None:
									best_debug_candidates.append(
										(
											best_a_score,
											t_score,
											best_author_tag.get_text(strip=True),
											candidate_title,
										)
									)

								if (
									best_author_tag is not None
									and best_a_score >= AUTHOR_THRESHOLD
									and t_score >= TITLE_THRESHOLD
								):
									combined_score = (t_score + best_a_score) / 2.0
									if best_match is None or combined_score > best_match["combined_score"]:
										best_match = {
											"card": card,
											"title": candidate_title,
											"title_link": candidate_title_link,
											"autor": best_author_tag.get_text(strip=True),
											"autor_link": (best_author_tag.get("href") or "").strip(),
											"title_score": t_score,
											"author_score": best_a_score,
											"combined_score": combined_score,
										}

							if not best_match:
								print("**************************")
								print(
									f"Autor i tytuł nie pasuje dla: {record} "
									f"(próg autor>={AUTHOR_THRESHOLD}, tytuł>={TITLE_THRESHOLD})"
								)
								best_debug_candidates.sort(key=lambda x: (x[0] + x[1]) / 2.0, reverse=True)
								for a_s, t_s, c_auth, c_tit in best_debug_candidates[:3]:
									print(f"   kandydat: '{c_auth} - {c_tit}' (autor: {a_s:.1f}%, tytuł: {t_s:.1f}%)")
								set_progress((nr_of_record / len(records)) * 100)
								continue

							card = best_match["card"]
							title = best_match["title"]
							title_link = best_match["title_link"]
							autor = best_match["autor"]
							autor_link = best_match["autor_link"]

							stars_tag = card.select_one("span.rating__avarage")
							stars = stars_tag.get_text(strip=True) if stars_tag else "0"

							rating = card.select_one("span.rating__text")
							match = re.search(r"(\d+)", rating.get_text()) if rating else None
							allRating = match.group(1) if match else "0"

							readers_tag = card.select_one("span.book-card__readers span.book-card__highlighted")
							readers = readers_tag.get_text(strip=True) if readers_tag else "0"

							reviews_tag = card.select_one("span.book-card__reviews span.book-card__highlighted")
							reviews = reviews_tag.get_text(strip=True) if reviews_tag else "0"

							print(
								f"Title: {title} "
								f"Autor: {autor} "
								f"Stars: {stars} "
								f"AllRating: {allRating} "
								f"Readers: {readers} "
								f"Reviews: {reviews}"
							)

							# getting description and category
							book_link = urllib.parse.urljoin("https://lubimyczytac.pl", title_link)

							print(book_link)

							book_page = fetch_with_retry(session, book_link)
							if stop_threads:
								set_status("STOP")
								break

							if book_page and book_page.status_code == 200:
								book_soup = BeautifulSoup(book_page.content, "html.parser")

								cat = book_soup.select_one("a.book__category")

								if cat:
									category = cat.get_text(strip=True)
								else:
									print(f"Brak kategorii: {book_link}")
									category = ""

								desc_tag = book_soup.select_one("div#book-description")

								if desc_tag:
									desc = desc_tag.get_text("\n", strip=True)
								else:
									print(f"Brak opisu: {book_link}")
									desc = ""
							else:
								code = book_page.status_code if book_page else "brak odpowiedzi"
								print(f"Nie udało się pobrać strony książki ({code}): {book_link}")

							print("Category:", category)

							data = [
								title,
								title_link,
								autor,
								autor_link,
								stars,
								allRating,
								readers,
								reviews,
								category,
								desc,
								1,
								record[0],
								record[1],
							]
							print("Szukam:", record)
							print("Znalazłem:", title, autor)

							recent_lines = (text_label + f"szukamy: {', '.join(str(x) for x in data[:2])}\n").splitlines()[-8:]
							text_label = "\n".join(recent_lines) + ("\n" if recent_lines else "")

							updateData(data)
						else:
							status_code = page.status_code
							win.after(
								0,
								lambda code=status_code: messagebox.showerror(
									"Błąd połączenia",
									f"Brak odpowiedzi ze strony! Spróbuj ponownie.\n{code}",
									parent=win,
								),
							)
							print(status_code)

						set_log(text_label)
						set_progress((nr_of_record / len(records)) * 100)
						time.sleep(1.5)

					if not stop_threads:
						set_status(f"ZAKOŃCZONO ({len(records)}/{len(records)})")
			finally:
				win.after(0, lambda: btn_start.config(state="normal"))

		threading.Thread(target=run_update_worker, daemon=True).start()

	def on_close():
		stop()
		win.destroy()

	btn_frame = ttk.Frame(win)
	btn_frame.pack(pady=(0, 12))

	btn_start = Button(btn_frame, text="START", command=on_start_update, width=14, font=("Arial", 12, "bold"))
	btn_start.pack(side="left", padx=8)

	btn_stop = Button(btn_frame, text="STOP", command=stop, width=14, font=("Arial", 12, "bold"))
	btn_stop.pack(side="left", padx=8)

	win.protocol("WM_DELETE_WINDOW", on_close)


def main():
	make_new_DB()
	root = Tk()
	root.title("Biblioteka")
	root.geometry("1100x800")

	bg = ImageTk.PhotoImage(Image.open("image/bk3.jpg"))
	canvas = Canvas(root)
	canvas.pack(fill="both", expand=True)
	canvas.bg = bg  # Keep reference so the background image is not garbage-collected
	canvas.create_image(
		0,
		0,
		image=bg,
		anchor="nw",
	)

	canvas.create_text(
		250,
		150,
		text="Biblioteka",
		font=font,
	)

	btn = Button(
		root,
		text="DODAJ KSIAŻKI Z PLIKU",
		command=addData,
		width=20,
		height=2,
		relief=SOLID,
		font=("arial", 18),
	)
	btn0 = Button(
		root,
		text="POKAŻ KSIĄŻKI",
		command=view,
		width=20,
		height=2,
		relief=SOLID,
		font=("arial", 18),
	)
	btn1 = Button(
		root,
		text="USUŃ BAZĘ DANYCH",
		command=drop,
		width=20,
		height=2,
		relief=SOLID,
		font=("arial", 18),
	)
	btn2 = Button(
		root,
		text="AKTUALIZUJ \n z lubimyczytać.pl",
		command=lambda: update_window(root),
		width=20,
		height=2,
		relief=SOLID,
		font=("arial", 18),
	)
	btn3 = Button(
		root,
		text="DODAJ OKŁADKI\n Z Google",
		command=img_scraper.scraper,
		width=20,
		height=3,
		relief=SOLID,
		font=("arial", 18),
	)
	btn_canvas = canvas.create_window(100, 200, anchor="nw", window=btn)
	btn_canvas = canvas.create_window(100, 300, anchor="nw", window=btn0)
	btn_canvas = canvas.create_window(100, 400, anchor="nw", window=btn1)
	btn_canvas = canvas.create_window(100, 500, anchor="nw", window=btn2)
	btn_canvas = canvas.create_window(100, 600, anchor="nw", window=btn3)

	root.mainloop()


if __name__ == "__main__":
	main()