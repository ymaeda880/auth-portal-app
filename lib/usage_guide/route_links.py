# -*- coding: utf-8 -*-
"""ガイド本文のHTMLに埋め込める、PAIS内のページへの共通ボタン。

guide-note 内の guide-route の直後など、必要な場所だけで呼び出す。
移動先は現在のPAIS接続先を使い、ログイン処理は移動先に任せる。
Streamlitの描画やセッション変更は行わない。
"""
from __future__ import annotations

from html import escape
import re
from urllib.parse import quote


# ボタンの見た目はここで一元管理する。
# HTML本文だけで使用できるよう、返却するリンクのstyle属性に設定する。
JUMP_BUTTON_STYLE = (
    "display:inline-block;"
    "margin:8px 0 2px;"
    "padding:7px 14px;"
    "border:1px solid #42699F;"
    "border-radius:6px;"
    "background-color:#42699F;"
    "color:#FFFFFF;"
    "font-size:0.92rem;"
    "font-weight:600;"
    "line-height:1.5;"
    "text-decoration:none;"
)


def guide_jump_button(*, app_key: str, page_path: str, label: str) -> str:
    """アプリ名・st.Pageのurl_path・表示名から、同じタブで開くリンクを返す。

    例：guide_jump_button(
        app_key="text_studio",
        page_path="03_文章校正",
        label="文章校正を開く",
    )

    app_keyはPAISのアプリ識別名。page_pathはファイル名ではなく、
    対象アプリのapp.pyで登録したurl_pathを、URLエンコードせずに渡す。
    説明文字列を解析して移動先を推測することはしない。
    """
    if not isinstance(app_key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", app_key):
        raise ValueError("app_keyにはPAISのアプリ識別名を指定してください。")
    if (
        not isinstance(page_path, str)
        or not page_path
        or page_path != page_path.strip()
        or page_path in {".", ".."}
        or any(c in page_path for c in "/\\?#%:")
        or any(ord(c) < 32 or ord(c) == 127 for c in page_path)
    ):
        raise ValueError("page_pathには対象ページのurl_pathを指定してください。")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("ボタンの表示名を指定してください。")

    path = f"/{app_key}/{quote(page_path, safe='')}"
    caption = label.strip()
    help_text = escape(caption, quote=True)
    return (
        f'<a class="guide-jump-button" href="{escape(path, quote=True)}" '
        f'target="_self" '
        f'title="{help_text}" aria-label="{help_text}" '
        f'style="{JUMP_BUTTON_STYLE}">'
        f'{escape(caption)} <span aria-hidden="true">↗</span></a>'
    )
