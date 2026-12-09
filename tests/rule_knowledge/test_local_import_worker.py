"""Focused unit tests for local_import_worker resilience, skip_images, and glossary prompt placement."""
import io
import urllib.error

import fitz
import pytest
from PIL import Image

from src import local_import_worker as worker


def _sample_png():
    buf = io.BytesIO()
    Image.new('RGB', (100, 100), color=(120, 160, 200)).save(buf, format='PNG')
    return buf.getvalue()


def test_skip_images_skips_embedded_images_on_text_pages_but_keeps_scanned_pages(tmp_path, monkeypatch):
    png = _sample_png()
    calls = []

    def infer(model, prompt, game_id, operation, image=None, report_usage=None, transcribe=False):
        calls.append((model, image is not None))
        return (
            {'title': '標題', 'translation': '翻譯內容', 'category': '進行遊戲'},
            {'id': str(len(calls)) * 32, 'model': model, 'prompt_tokens': 10, 'output_tokens': 10},
        )

    monkeypatch.setattr(worker, 'local_chat', infer)
    with fitz.open() as pdf:
        text_page = pdf.new_page(width=600, height=800)
        text_page.insert_textbox(fitz.Rect(40, 40, 560, 300), 'Rule text on a normal page. ' * 20)
        text_page.insert_image(fitz.Rect(100, 400, 300, 560), stream=png)
        scanned_page = pdf.new_page(width=600, height=800)
        scanned_page.insert_image(fitz.Rect(40, 40, 560, 760), stream=png)
        r_text = worker.page_work(pdf, 1, tmp_path, 'game', skip_images=True)
        r_scan = worker.page_work(pdf, 2, tmp_path, 'game', skip_images=True)

    assert len(r_text['rules']) == 1
    assert any('略過嵌入式圖片' in w for w in r_text['warnings'])
    assert calls[0][1] is False
    assert len(r_scan['rules']) >= 1
    assert any(is_img for _, is_img in calls[1:])


def test_local_chat_maps_ollama_token_repeat_500_to_truncation(tmp_path, monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_LOCAL_ROOT', str(tmp_path))
    monkeypatch.setenv('KNOWLEDGE_DISABLE_LOCAL_ENV', 'true')
    for d in ('cache', 'data', 'db'):
        (tmp_path / d).mkdir(exist_ok=True)

    def fail_repeat(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            500,
            'Internal Server Error',
            {},
            io.BytesIO(b'{"error":"prediction aborted, token repeat limit reached"}'),
        )

    def fail_other_500(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            500,
            'Internal Server Error',
            {},
            io.BytesIO(b'{"error":"out of memory"}'),
        )

    monkeypatch.setattr(worker, 'open_local', fail_repeat)
    with pytest.raises(ValueError, match='Local response truncated'):
        worker.local_chat('qwen3:8b', 'test prompt', 'game', 'import-page-1-0')

    monkeypatch.setattr(worker, 'open_local', fail_other_500)
    with pytest.raises(worker.LocalServiceUnavailable):
        worker.local_chat('qwen3:8b', 'test prompt', 'game', 'import-page-1-1')


def test_glossary_prompt_precedes_source_text(tmp_path, monkeypatch):
    prompts = []

    def infer(model, prompt, game_id, operation, image=None, report_usage=None, transcribe=False):
        prompts.append(prompt)
        return (
            {'title': '科技卡', 'translation': '打出科技卡。', 'category': '進行遊戲'},
            {'id': '1' * 32, 'model': model, 'prompt_tokens': 10, 'output_tokens': 10},
        )

    monkeypatch.setattr(worker, 'local_chat', infer)
    glossary = {'Technology Card': {'chinese': '科技卡', 'aliases': []}}
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_textbox(fitz.Rect(40, 40, 560, 300), 'Play a Technology Card during the Technology Phase. ' * 8)
        worker.page_work(pdf, 1, tmp_path, 'game', glossary=glossary, skip_images=True)

    assert len(prompts) == 1
    assert 'Technology Card＝科技卡' in prompts[0]
    assert prompts[0].index('Technology Card＝科技卡') < prompts[0].index('\n來源：\n')
