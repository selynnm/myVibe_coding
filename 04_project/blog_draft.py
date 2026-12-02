from pathlib import Path
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".heic"}
MIN_PHOTOS = 3
MAX_PHOTOS = 5


def build_draft(topic, notes, photos, video_name="", video_caption=""):
    topic = topic.strip()
    notes = [line.strip() for line in notes.splitlines() if line.strip()]
    if not topic or not notes:
        raise ValueError("글 주제와 메모를 입력해 주세요.")
    if not MIN_PHOTOS <= len(photos) <= MAX_PHOTOS:
        raise ValueError("사진을 3~5장 첨부해 주세요.")
    video_name, video_caption = video_name.strip(), video_caption.strip()
    if bool(video_name) != bool(video_caption):
        raise ValueError("영상 파일명과 장면 설명을 함께 입력해 주세요.")

    first_caption = photos[0][1].strip()
    titles = (
        f"{topic} 후기",
        f"{topic} 사진 기록",
        f"{first_caption}으로 시작하는 {topic} 후기" if first_caption
        else f"사진으로 돌아본 {topic}",
    )
    opening = f"첫 사진은 {first_caption} 장면입니다." if first_caption else "첫 사진부터 순서대로 정리했습니다."
    sections = [f"{topic} 이야기를 사진과 함께 정리했습니다.\n{opening}", "기억에 남은 점\n" + "\n".join(notes)]

    album = ["사진과 영상" if video_name else "사진으로 남긴 장면"]
    for index, (path, caption) in enumerate(photos, 1):
        caption = caption.strip() or "사진 설명 [확인 필요]"
        album.append(f"[사진 {index} — {Path(path).name}]\n{caption}")
    if video_name:
        album.append(f"[영상 — {video_name}]\n{video_caption}")
    sections.append("\n\n".join(album))
    tags = dict.fromkeys(re.findall(r"[가-힣A-Za-z0-9]+", topic) + ["후기"])
    sections.append(" ".join(f"#{tag}" for tag in tags))
    return titles, "\n\n".join(sections)


class DraftApp:
    def __init__(self, root):
        self.root = root
        self.photos = []
        self.generated_text = None
        self.topic = tk.StringVar()
        self.video_name = tk.StringVar()
        self.video_caption = tk.StringVar()
        self.title = tk.StringVar()
        self.status = tk.StringVar(value="사진에 설명을 붙이면 본문과 캡션에 반영됩니다.")

        root.title("네이버 블로그 초안 생성기")
        root.geometry("1100x740")
        root.minsize(890, 670)
        style = ttk.Style(root)
        style.configure("Heading.TLabel", font=("맑은 고딕", 15, "bold"))
        root.option_add("*Font", "맑은고딕 10")

        page = ttk.Frame(root, padding=20)
        page.pack(fill="both", expand=True)
        page.columnconfigure((0, 1), weight=1, uniform="panels")
        page.rowconfigure(1, weight=1)
        ttk.Label(page, text="네이버 블로그 초안 생성기", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14)
        )

        inputs = ttk.LabelFrame(page, text="글감", padding=12)
        inputs.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        self.add_field(inputs, "글 주제", self.topic)
        ttk.Label(inputs, text="메모 · 방문 계기나 인상 깊었던 점을 한 줄씩 입력해 주세요.").pack(anchor="w")
        self.notes = tk.Text(inputs, height=5, wrap="word", undo=True)
        self.notes.pack(fill="x", pady=(4, 12))

        buttons = ttk.Frame(inputs)
        buttons.pack(fill="x", pady=(0, 4))
        ttk.Button(buttons, text="사진 첨부", command=self.add_photos).pack(side="left")
        ttk.Button(buttons, text="위로", command=lambda: self.move_photo(-1)).pack(side="left", padx=(6, 0))
        ttk.Button(buttons, text="아래로", command=lambda: self.move_photo(1)).pack(side="left")
        ttk.Button(buttons, text="빼기", command=self.remove_photo).pack(side="left")
        self.photo_list = tk.Listbox(inputs, height=5, exportselection=False)
        self.photo_list.pack(fill="x")
        self.photo_list.bind("<<ListboxSelect>>", lambda event: self.select_photo())
        self.caption = tk.StringVar()
        self.caption_entry = self.add_field(inputs, "선택한 사진 설명", self.caption)
        self.caption_entry.state(["disabled"])
        self.caption.trace_add("write", self.save_caption)

        self.add_field(inputs, "영상 파일명 (선택)", self.video_name)
        self.add_field(inputs, "영상 장면 설명 (선택)", self.video_caption)
        ttk.Button(inputs, text="초안 생성", command=self.generate).pack(anchor="e")

        output = ttk.LabelFrame(page, text="초안 편집", padding=12)
        output.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        ttk.Label(output, text="제목 후보를 고르거나 제목을 직접 수정해 주세요.").pack(anchor="w")
        self.titles = ttk.Combobox(output, textvariable=self.title)
        self.titles.pack(fill="x", pady=(4, 8))

        body_frame = ttk.Frame(output)
        body_frame.pack(fill="both", expand=True)
        self.body = tk.Text(body_frame, width=1, height=10, wrap="word", undo=True)
        scroll = ttk.Scrollbar(body_frame, command=self.body.yview)
        self.body.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.body.pack(side="left", fill="both", expand=True)

        copy_bar = ttk.Frame(output)
        copy_bar.pack(fill="x", pady=(10, 0))
        ttk.Button(copy_bar, text="제목 복사", command=lambda: self.copy(self.title.get(), "제목")).pack(side="left")
        ttk.Button(copy_bar, text="본문 복사", command=lambda: self.copy(self.read_body(), "본문")).pack(side="left", padx=6)
        ttk.Label(page, textvariable=self.status).grid(row=2, column=0, columnspan=2, sticky="w", pady=(12, 0))

    def add_field(self, parent, label, variable):
        ttk.Label(parent, text=label).pack(anchor="w")
        entry = ttk.Entry(parent, textvariable=variable)
        entry.pack(fill="x", pady=(4, 10))
        return entry

    def add_photos(self):
        files = filedialog.askopenfilenames(
            parent=self.root,
            title="사진 선택",
            filetypes=[("사진", "*.jpg *.jpeg *.png *.webp *.gif *.bmp *.heic")],
        )
        if not files:
            return
        existing = {Path(path).resolve() for path, _ in self.photos}
        new = {}
        for file in files:
            path = Path(file).resolve()
            if path.suffix.lower() in PHOTO_TYPES and path.is_file() and path not in existing:
                new[path] = None
        if len(self.photos) + len(new) > MAX_PHOTOS:
            self.status.set("사진은 최대 5장까지 첨부할 수 있습니다. 선택할 사진 수를 줄여 주세요.")
            return
        if not new:
            self.status.set("추가할 수 있는 새 사진이 없습니다.")
            return
        first_new = len(self.photos)
        self.photos.extend((str(path), "") for path in new)
        self.refresh_photos(first_new)
        self.status.set(f"사진 {len(self.photos)}장을 첨부했습니다.")

    def selected_index(self):
        selection = self.photo_list.curselection()
        return selection[0] if selection else None

    def refresh_photos(self, selection):
        self.photo_list.delete(0, "end")
        for index, (path, _) in enumerate(self.photos, 1):
            self.photo_list.insert("end", f"{index}. {Path(path).name}")
        if selection is not None:
            self.photo_list.selection_set(selection)
            self.photo_list.see(selection)
        self.select_photo()

    def select_photo(self):
        index = self.selected_index()
        self.caption_entry.state(["disabled"] if index is None else ["!disabled"])
        self.caption.set("" if index is None else self.photos[index][1])

    def save_caption(self, *_):
        index = self.selected_index()
        if index is not None:
            path, _ = self.photos[index]
            self.photos[index] = (path, self.caption.get())

    def move_photo(self, offset):
        index = self.selected_index()
        if index is None or not 0 <= index + offset < len(self.photos):
            return
        new_index = index + offset
        self.photos[index], self.photos[new_index] = self.photos[new_index], self.photos[index]
        self.refresh_photos(new_index)
        self.status.set("사진 순서를 바꿨습니다. 초안을 다시 생성하면 새 순서가 반영됩니다.")

    def remove_photo(self):
        index = self.selected_index()
        if index is None:
            return
        self.photos.pop(index)
        self.refresh_photos(min(index, len(self.photos) - 1) if self.photos else None)
        self.status.set(f"사진 {len(self.photos)}장이 첨부되어 있습니다.")

    def read_body(self):
        return self.body.get("1.0", "end-1c")

    def generate(self):
        try:
            titles, body = build_draft(
                self.topic.get(), self.notes.get("1.0", "end-1c"), self.photos,
                self.video_name.get(), self.video_caption.get(),
            )
        except ValueError as error:
            self.status.set(str(error))
            return
        if self.generated_text and (self.title.get() not in self.titles["values"] or self.read_body() != self.generated_text):
            if not messagebox.askyesno("초안 다시 생성", "수정한 초안을 새 초안으로 바꾸시겠습니까?", parent=self.root):
                return
        self.titles.configure(values=titles)
        self.title.set(titles[0])
        self.body.delete("1.0", "end")
        self.body.insert("1.0", body)
        self.body.edit_reset()
        self.generated_text = body
        self.status.set("초안을 생성했습니다. 제목과 본문을 편집하거나 복사할 수 있습니다.")

    def copy(self, value, label):
        if not value.strip():
            self.status.set("복사할 내용이 없습니다.")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(value)
        self.status.set(f"{label}을 복사했습니다. 네이버 블로그 편집기에 붙여넣으세요.")


if __name__ == "__main__":
    window = tk.Tk()
    DraftApp(window)
    window.mainloop()
