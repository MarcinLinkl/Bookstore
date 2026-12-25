# Import required libraries
from tkinter import *
from tkinter import ttk
from PIL import ImageTk, Image
# Create an instance of tkinter window
import io
import os
import re
import threading
import urllib.parse
import requests
from sql import *
from text_utils import strip_diacritics


font = ("Comic Sans MS", 30, "bold")

global thread_stop
thread_stop = False

DOWNLOAD_DIR = "downloads"
HTTP_TIMEOUT = 6
HEADERS = {"User-Agent": "BookstoreScraper/1.0"}


def sanitize_filename(name: str) -> str:
	cleaned = re.sub(r'[\\/:*?"<>|]+', "_", name)
	cleaned = " ".join(cleaned.split()).strip(" .")
	return cleaned[:120] or "cover"


def extract_downloaded_path(paths):
	if isinstance(paths, tuple) and len(paths) > 0 and isinstance(paths[0], dict):
		for file_list in paths[0].values():
			if file_list:
				return file_list[0]
	elif isinstance(paths, dict):
		for file_list in paths.values():
			if file_list:
				return file_list[0]
	elif isinstance(paths, str) and paths:
		return paths
	return None


def _candidate_cover_urls_from_doc(doc: dict):
	urls = []
	if doc.get("cover_i"):
		urls.append(f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-L.jpg")
	for isbn in (doc.get("isbn") or [])[:2]:
		urls.append(f"https://covers.openlibrary.org/b/isbn/{isbn}-L.jpg")
	for oclc in (doc.get("oclc") or [])[:2]:
		urls.append(f"https://covers.openlibrary.org/b/oclc/{oclc}-L.jpg")
	for olid in (doc.get("edition_key") or [])[:2]:
		urls.append(f"https://covers.openlibrary.org/b/olid/{olid}-L.jpg")
	return urls


def _detect_image_extension(raw_bytes: bytes):
	if not raw_bytes or len(raw_bytes) < 1500:
		return None
	try:
		with Image.open(io.BytesIO(raw_bytes)) as im:
			im.verify()
			fmt = (im.format or "").upper()
		if fmt == "JPEG":
			return ".jpg"
		if fmt == "PNG":
			return ".png"
		if fmt == "WEBP":
			return ".webp"
		return None
	except Exception:
		return None


def _fetch_openlibrary_cover_bytes(session: requests.Session, query_text: str):
	url = (
		"https://openlibrary.org/search.json?q="
		+ urllib.parse.quote_plus(query_text)
		+ "&limit=5"
	)
	resp = session.get(url, headers=HEADERS, timeout=HTTP_TIMEOUT)
	resp.raise_for_status()
	docs = resp.json().get("docs") or []

	seen_urls = set()
	for doc in docs:
		if thread_stop:
			return None
		for img_url in _candidate_cover_urls_from_doc(doc):
			if thread_stop:
				return None
			if img_url in seen_urls:
				continue
			seen_urls.add(img_url)
			try:
				img_resp = session.get(
					img_url, headers=HEADERS, timeout=HTTP_TIMEOUT, allow_redirects=True
				)
				if img_resp.status_code != 200:
					continue
				ext = _detect_image_extension(img_resp.content)
				if ext:
					return img_resp.content, ext, img_url
			except requests.RequestException:
				continue

	return None


def download_with_retry_query(downloader, full_query_row):
	# Najpierw próbujemy po autorze i tytule, a w razie braku po samym tytule
	author_title = " ".join(
		str(p) for p in full_query_row[:2] if p is not None and str(p).strip()
	)
	title_only = (
		str(full_query_row[1]).strip()
		if len(full_query_row) > 1 and full_query_row[1] is not None
		else ""
	)

	candidates = [author_title, title_only]
	tried = set()
	session = downloader

	for raw_q in candidates:
		if thread_stop:
			return None
		kw = " ".join(strip_diacritics(raw_q).split())
		if not kw or kw in tried:
			continue
		tried.add(kw)

		try:
			found = _fetch_openlibrary_cover_bytes(session, kw)
			if not found:
				continue
			raw_bytes, ext, source_url = found
			slug = sanitize_filename(kw)
			folder_path = os.path.join(DOWNLOAD_DIR, slug)
			os.makedirs(folder_path, exist_ok=True)
			file_path = os.path.join(folder_path, f"1.{slug}{ext}")
			with open(file_path, "wb") as f:
				f.write(raw_bytes)
			print(f"Pobrano okładkę dla '{kw}': {source_url}")
			return file_path
		except requests.Timeout:
			print(f"Timeout Open Library dla '{kw}'")
		except requests.RequestException as e:
			print(f"Błąd sieci Open Library dla '{kw}': {e}")
		except Exception as e:
			print(f"Błąd pobierania dla '{kw}': {e}")

	return None


def scraper():

	def set_status(text):
		win.after(0, lambda t=text: mainLabel.config(text=t))

	def set_progress(val, n_rec, total):
		win.after(
			0,
			lambda v=val, n=n_rec, tot=total: (
				my_progress.configure(value=v),
				value_label.config(text=f"Current Progress: {v}%  - {n}/{tot}"),
			),
		)

	def set_start_enabled(enabled: bool):
		state = "normal" if enabled else "disabled"
		win.after(0, lambda s=state: b1.config(state=s))

	def start_img_scrape():
		set_start_enabled(False)
		global thread_stop
		thread_stop = False

		try:
			set_status("start")
			query_set = read_Data_Img(1, "Autor", "Tytuł", "Wydawnictwo", "Rok_wydania")
			if not query_set:
				set_status("brak rekordów")
				return

			n_record = 0
			total = len(query_set)

			# Wspólna sesja HTTP ponowne wykorzystuje połączenia i przyspiesza pobieranie
			with requests.Session() as session:
				for query in query_set:
					if thread_stop:
						break

					n_record += 1
					print(total)
					print(n_record)

					downloaded_path = download_with_retry_query(session, query)
					if thread_stop:
						break

					val = round(n_record / total * 100, 4)
					set_progress(val, n_record, total)

					if downloaded_path:
						print("Zapisano plik:", downloaded_path)
						data = ["1", query[0], query[1]]
						updateData_IMG(data)
					else:
						print(f"Nie pobrano obrazu dla: {query}")

			if thread_stop:
				set_status("stop")
			else:
				set_status("gotowe")
		finally:
			set_start_enabled(True)
		# return(paths)

	def stop_img_scrape():

		global thread_stop
		thread_stop = True

		print("stop")

		mainLabel.config(text="stop")
		b1["state"] = "normal"

	def quit():
		stop_img_scrape()
		win.destroy()

	win = Toplevel()
	win.title("Img scrapper")
	# Define the geometry of the window
	win.geometry("700x600")

	frame = Frame(win, width=600, height=400)
	frame.pack()
	frame.place(anchor="center", relx=0.5, rely=0.5)

	img = ImageTk.PhotoImage(Image.open("image/bk3.jpg"))

	# Create a Label Widget to display the text or Image on frame
	label = Label(frame, image=img)
	label.image = img
	label.pack()
	text = "Pobieraj obrazy"

	mainLabel = Label(win, text=text, font=font, background="#F5EAB2")
	mainLabel.place(relx=0.5, rely=0.2, anchor=CENTER)

	my_progress = ttk.Progressbar(win, orient=HORIZONTAL, length=300, mode="determinate")
	my_progress.place(relx=0.5, rely=0.1, anchor=CENTER)
	my_progress["value"] = 0

	value_label = ttk.Label(win, text="")
	value_label.pack(side=TOP, anchor=NW)

	b1 = Button(
		win,
		text="Start",
		font=font,
		bg="olive",
		highlightthickness=0,
		width=16,
		height=1,
		bd=0,
		command=lambda: threading.Thread(target=start_img_scrape, daemon=True).start(),
	)
	b1.place(relx=0.5, rely=0.35, anchor=CENTER)

	b2 = Button(
		win,
		text="Stop",
		font=font,
		bg="olive",
		highlightthickness=0,
		width=16,
		height=1,
		bd=0,
		command=stop_img_scrape,
	)
	b2.place(relx=0.5, rely=0.55, anchor=CENTER)

	b3 = Button(
		win,
		text="Quit",
		font=font,
		bg="olive",
		highlightthickness=0,
		width=16,
		height=1,
		bd=0,
		command=quit,
	)
	b3.place(relx=0.5, rely=0.75, anchor=CENTER)

	win.protocol("WM_DELETE_WINDOW", quit)