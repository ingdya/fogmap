"""Desktop playground for scrambling, comparing, and restoring text."""

from __future__ import annotations

import secrets
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import cast

from .decoder import decode_document
from .models import EncodeResult, ScrambleLevel
from .scrambler import scramble_document

_EXAMPLE_TEXT = (
    "첫째, 해안 관측소의 센서는 새벽마다 12분 늦게 반응했다. "
    "운영팀은 매일 오전 8시에 보정 작업을 예약했다.\n"
    "하지만 보정 뒤에도 파도 높이는 2.4미터로 기록됐고, "
    "인근 부표의 경고등은 세 번 깜박였다.\n\n"
    "둘째, 북쪽 창고의 온도는 18도였으며 오래된 환풍기는 낮은 소리를 냈다. "
    "관리자는 다음 점검을 금요일로 미뤘다.\n"
    "그 결과 배송 목록은 오후에 다시 정리됐지만, "
    "파란 상자 하나는 이미 다른 방으로 옮겨져 있었다.\n\n"
    "마지막으로 회의에서는 예산을 7퍼센트 줄이기로 했다. "
    "새 센서 교체 비용은 다음 달 보고서에 따로 남기기로 했다."
)


class FogmapPlayground:
    """Own the Tk widgets and the current reversible playground session."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Fogmap Playground")
        self.root.geometry("1280x820")
        self.root.minsize(900, 600)
        self.root.configure(background="#11151c")

        self._exact_source: str | None = None
        self._source_edited = False
        self._ignore_source_events = False
        self._result: EncodeResult | None = None
        self._restored_text: str | None = None

        self.level_var = tk.IntVar(value=2)
        self.seed_var = tk.StringVar(value=str(secrets.randbits(63)))
        self.status_var = tk.StringVar(value="예시 문서를 불러왔습니다.")

        self._configure_style()
        self._build_layout()
        self._set_source_text(_EXAMPLE_TEXT, exact_text=_EXAMPLE_TEXT)
        self._scramble(show_errors=False)

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#11151c")
        style.configure("Panel.TFrame", background="#1a202a")
        style.configure("TLabel", background="#11151c", foreground="#e8edf5")
        style.configure("Muted.TLabel", background="#11151c", foreground="#9aa6b7")
        style.configure("Title.TLabel", background="#11151c", foreground="#f4f6fb")
        style.configure("TButton", padding=(12, 8))
        style.configure("Accent.TButton", padding=(14, 8), font=("Segoe UI", 10, "bold"))
        style.configure("TCombobox", padding=5)
        style.configure("TNotebook", background="#1a202a", borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 8))

    def _build_layout(self) -> None:
        outer = ttk.Frame(self.root, padding=(20, 16, 20, 12))
        outer.grid(row=0, column=0, sticky="nsew")
        self.root.rowconfigure(0, weight=1)
        self.root.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)
        outer.columnconfigure(0, weight=1)

        header = ttk.Frame(outer)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        ttk.Label(
            header,
            text="FOGMAP  /  PLAYGROUND",
            style="Title.TLabel",
            font=("Segoe UI", 17, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            header,
            text="문맥은 끊고, 연상은 도약시키고, 원문은 언제든 복원합니다.",
            style="Muted.TLabel",
            font=("Malgun Gothic", 10),
        ).pack(anchor="w", pady=(3, 0))

        controls = ttk.Frame(outer)
        controls.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        controls.columnconfigure(6, weight=1)
        ttk.Button(controls, text="파일 열기", command=self._open_file).grid(
            row=0, column=0, padx=(0, 12)
        )
        ttk.Label(controls, text="강도", style="Muted.TLabel").grid(
            row=0, column=1, padx=(0, 6)
        )
        level_box = ttk.Combobox(
            controls,
            textvariable=self.level_var,
            values=("1", "2", "3"),
            state="readonly",
            width=5,
        )
        level_box.grid(row=0, column=2, padx=(0, 14))
        level_box.bind("<<ComboboxSelected>>", self._on_level_changed)
        ttk.Label(controls, text="Seed", style="Muted.TLabel").grid(
            row=0, column=3, padx=(0, 6)
        )
        ttk.Entry(controls, textvariable=self.seed_var, width=22).grid(
            row=0, column=4, padx=(0, 8)
        )
        ttk.Button(controls, text="새 시드", command=self._new_seed).grid(
            row=0, column=5, padx=(0, 12)
        )
        ttk.Button(
            controls,
            text="스크램블",
            style="Accent.TButton",
            command=self._scramble,
        ).grid(row=0, column=7)

        panes = ttk.Panedwindow(outer, orient=tk.HORIZONTAL)
        panes.grid(row=2, column=0, sticky="nsew")
        source_panel = ttk.Frame(panes, style="Panel.TFrame", padding=10)
        result_panel = ttk.Frame(panes, style="Panel.TFrame", padding=10)
        panes.add(source_panel, weight=1)
        panes.add(result_panel, weight=1)
        source_panel.rowconfigure(1, weight=1)
        source_panel.columnconfigure(0, weight=1)
        result_panel.rowconfigure(1, weight=1)
        result_panel.columnconfigure(0, weight=1)

        ttk.Label(source_panel, text="원문", style="TLabel", font=("Segoe UI", 11, "bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 8)
        )
        self.source_text = scrolledtext.ScrolledText(
            source_panel,
            wrap=tk.WORD,
            undo=True,
            font=("Malgun Gothic", 11),
            background="#10151d",
            foreground="#e8edf5",
            insertbackground="#f4f6fb",
            selectbackground="#525b83",
            relief=tk.FLAT,
            padx=12,
            pady=10,
        )
        self.source_text.grid(row=1, column=0, sticky="nsew")
        self.source_text.bind("<<Modified>>", self._on_source_modified)

        ttk.Label(
            result_panel,
            text="변환 결과",
            style="TLabel",
            font=("Segoe UI", 11, "bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.result_tabs = ttk.Notebook(result_panel)
        self.result_tabs.grid(row=1, column=0, sticky="nsew")
        scrambled_tab = ttk.Frame(self.result_tabs, style="Panel.TFrame", padding=4)
        restored_tab = ttk.Frame(self.result_tabs, style="Panel.TFrame", padding=4)
        self.scrambled_text = self._new_output_widget(scrambled_tab)
        self.restored_text = self._new_output_widget(restored_tab)
        self.scrambled_text.pack(fill=tk.BOTH, expand=True)
        self.restored_text.pack(fill=tk.BOTH, expand=True)
        self.result_tabs.add(scrambled_tab, text="스크램블")
        self.result_tabs.add(restored_tab, text="복원 원문")

        footer = ttk.Frame(outer)
        footer.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status_var, style="Muted.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.restore_button = ttk.Button(
            footer, text="원문 복원", command=self._restore
        )
        self.restore_button.grid(row=0, column=1, padx=(8, 0))
        self.save_scrambled_button = ttk.Button(
            footer, text="변환 결과 저장", command=self._save_scrambled
        )
        self.save_scrambled_button.grid(row=0, column=2, padx=(8, 0))
        self.save_restored_button = ttk.Button(
            footer, text="복원 원문 저장", command=self._save_restored
        )
        self.save_restored_button.grid(row=0, column=3, padx=(8, 0))
        self._update_action_states()

    def _new_output_widget(self, parent: ttk.Frame) -> scrolledtext.ScrolledText:
        return scrolledtext.ScrolledText(
            parent,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=("Malgun Gothic", 11),
            background="#10151d",
            foreground="#d7e3f5",
            insertbackground="#f4f6fb",
            selectbackground="#525b83",
            relief=tk.FLAT,
            padx=12,
            pady=10,
        )

    def _set_output(self, widget: scrolledtext.ScrolledText, value: str) -> None:
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", value)
        widget.configure(state=tk.DISABLED)

    def _set_source_text(self, value: str, *, exact_text: str | None = None) -> None:
        self._ignore_source_events = True
        self.source_text.edit_modified(False)
        self.source_text.delete("1.0", tk.END)
        self.source_text.insert("1.0", value)
        self.source_text.edit_modified(False)
        self._ignore_source_events = False
        self._source_edited = exact_text is None
        self._exact_source = exact_text

    def _current_source(self) -> str:
        if not self._source_edited and self._exact_source is not None:
            return self._exact_source
        return self.source_text.get("1.0", "end-1c")

    def _on_source_modified(self, _event: tk.Event[tk.Text]) -> None:
        if self._ignore_source_events or not self.source_text.edit_modified():
            return
        self.source_text.edit_modified(False)
        self._source_edited = True
        self._exact_source = None
        self._invalidate_result("원문이 수정되어 이전 변환 결과를 지웠습니다.")

    def _invalidate_result(self, status: str) -> None:
        self._result = None
        self._restored_text = None
        self._set_output(self.scrambled_text, "")
        self._set_output(self.restored_text, "")
        self.status_var.set(status)
        self._update_action_states()

    def _update_action_states(self) -> None:
        has_result = self._result is not None
        has_restored = self._restored_text is not None
        self.restore_button.configure(state=tk.NORMAL if has_result else tk.DISABLED)
        self.save_scrambled_button.configure(state=tk.NORMAL if has_result else tk.DISABLED)
        self.save_restored_button.configure(state=tk.NORMAL if has_restored else tk.DISABLED)

    def _open_file(self) -> None:
        selected = filedialog.askopenfilename(
            title="UTF-8 원문 열기",
            filetypes=(("텍스트 문서", "*.txt *.md *.csv *.log"), ("모든 파일", "*.*")),
        )
        if not selected:
            return
        path = Path(selected)
        try:
            exact_text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            messagebox.showerror("열기 실패", "UTF-8 텍스트 파일만 열 수 있습니다.")
            return
        except OSError as exc:
            messagebox.showerror("열기 실패", str(exc))
            return
        self._set_source_text(exact_text, exact_text=exact_text)
        self._invalidate_result(f"불러옴: {path.name}")
        self._scramble(show_errors=False)

    def _on_level_changed(self, _event: tk.Event[tk.Misc]) -> None:
        if self._result is not None:
            self._scramble(show_errors=True)

    def _new_seed(self) -> None:
        self.seed_var.set(str(secrets.randbits(63)))
        self._scramble(show_errors=True)

    def _scramble(self, *, show_errors: bool = True) -> None:
        source = self._current_source()
        if not source.strip():
            self._invalidate_result("원문을 입력하거나 파일을 열어 주세요.")
            return
        raw_seed = self.seed_var.get().strip()
        try:
            seed = int(raw_seed) if raw_seed else None
            level = cast(ScrambleLevel, self.level_var.get())
            self._result = scramble_document(source, level=level, seed=seed)
        except (ValueError, TypeError) as exc:
            self._invalidate_result("Seed는 정수로 입력해 주세요.")
            if show_errors:
                messagebox.showerror("변환 실패", f"Seed는 정수여야 합니다.\n\n{exc}")
            return
        except Exception as exc:
            self._invalidate_result("변환에 실패했습니다.")
            if show_errors:
                messagebox.showerror("변환 실패", str(exc))
            return

        self.seed_var.set(str(self._result.restore_map.seed))
        self._restored_text = None
        self._set_output(self.scrambled_text, self._result.scrambled_text)
        self._set_output(self.restored_text, "원문 복원 버튼을 누르면 결과가 표시됩니다.")
        self.result_tabs.select(0)  # type: ignore[no-untyped-call]
        self.status_var.set(
            f"완료 · 강도 {level} · seed {self._result.restore_map.seed} · "
            f"조각 {sum(n.node_type == 'content' for n in self._result.restore_map.nodes)}"
        )
        self._update_action_states()

    def _restore(self) -> None:
        if self._result is None:
            return
        try:
            self._restored_text = decode_document(
                self._result.scrambled_text, self._result.restore_map
            )
        except Exception as exc:
            messagebox.showerror("복원 실패", str(exc))
            return
        self._set_output(self.restored_text, self._restored_text)
        self.result_tabs.select(1)  # type: ignore[no-untyped-call]
        self.status_var.set("원문 복원 및 SHA-256 무결성 확인 완료")
        self._update_action_states()

    def _save_text(self, content: str | None, suggested_name: str, title: str) -> None:
        if content is None:
            return
        selected = filedialog.asksaveasfilename(
            title=title,
            initialfile=suggested_name,
            defaultextension=".txt",
            filetypes=(("UTF-8 텍스트", "*.txt"), ("모든 파일", "*.*")),
        )
        if not selected:
            return
        path = Path(selected)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
        except OSError as exc:
            messagebox.showerror("저장 실패", str(exc))
            return
        self.status_var.set(f"저장 완료: {path}")

    def _save_scrambled(self) -> None:
        content = self._result.scrambled_text if self._result is not None else None
        self._save_text(content, "scrambled.txt", "변환 결과 저장")

    def _save_restored(self) -> None:
        self._save_text(self._restored_text, "restored.txt", "복원 원문 저장")


def main() -> None:
    """Launch the desktop playground."""
    root = tk.Tk()
    FogmapPlayground(root)
    root.mainloop()
