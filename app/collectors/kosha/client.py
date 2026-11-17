"""Public read endpoints verified against KOSHA's deployed page and responses."""
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests

ORIGIN = 'https://portal.kosha.or.kr'
BOARD_URL = ORIGIN + '/archive/imprtnDsstrAlrame/CSADV50000/CSADV50000M01'
LIST_URL = ORIGIN + '/api/portal24/bizC/p/CSADV50000/selectImprtnDsstrSirnList'
FILES_URL = ORIGIN + '/api/portal24/bizA/p/files/getFileList'
DOWNLOAD_URL = ORIGIN + '/api/portal24/bizA/p/files/downloadAtchFile'


class CollectionError(Exception):
    """A public, credential-free error code suitable for collection metadata."""


class KoshaClient:
    def __init__(self, *, session=None, interval=1.0, attempts=3, timeout=(10, 40), sleep=time.sleep):
        if interval < 0.5 or not 1 <= attempts <= 5:
            raise ValueError('요청 간격은 0.5초 이상, 재시도 횟수는 1~5여야 합니다.')
        self.session = session or requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
            'Referer': BOARD_URL,
        })
        self.interval, self.attempts, self.timeout, self.sleep = interval, attempts, timeout, sleep
        self.requests_made = 0
        self._last_request = None

    def _request(self, method, url, *, _attempts=None, **kwargs):
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != 'portal.kosha.or.kr':
            raise CollectionError('untrusted_source_url')
        attempts = self.attempts if _attempts is None else _attempts
        for attempt in range(attempts):
            if self._last_request is not None:
                self.sleep(max(0, self.interval - (time.monotonic() - self._last_request)))
            self._last_request = time.monotonic()
            self.requests_made += 1
            try:
                response = self.session.request(method, url, timeout=self.timeout, allow_redirects=False, **kwargs)
            except (requests.Timeout, requests.ConnectionError):
                if attempt + 1 == attempts:
                    raise CollectionError('network_unavailable') from None
                self.sleep(min(2 ** attempt, 30))
                continue
            if response.status_code in {408, 429, 500, 502, 503, 504}:
                retry_after = response.headers.get('Retry-After', '')
                response.close()
                if attempt + 1 == attempts:
                    raise CollectionError('http_retry_exhausted')
                delay = min(float(retry_after), 30) if retry_after.isdigit() else min(2 ** attempt, 30)
                self.sleep(max(self.interval, delay))
                continue
            if response.status_code != 200:
                response.close()
                raise CollectionError(f'http_{response.status_code}')
            return response
        raise CollectionError('http_retry_exhausted')

    def _json(self, url, payload):
        response = self._request('POST', url, json=payload)
        try:
            data = response.json()
            if not isinstance(data, dict) or data.get('result') != 'success':
                raise CollectionError('unexpected_api_response')
            return data['payload']
        except (ValueError, KeyError):
            raise CollectionError('invalid_api_json') from None
        finally:
            response.close()

    def list_posts(self, page: int, since: date, until: date):
        payload = self._json(LIST_URL, {
            'crtrDate': [since.isoformat(), until.isoformat()],
            'pstSeCd': '', 'tpbizCd': '', 'typeCd': '', 'sggCd': '', 'ocrnDate': '',
            'page': page, 'resultPageTotalCnt': 0, 'rowsPerPage': 8,
        })
        if (not isinstance(payload, dict) or not isinstance(payload.get('imprtnDsstrSirnList'), list)
                or type(payload.get('totalCount')) is not int):
            raise CollectionError('invalid_post_list')
        # The API embeds large preview images. Do not retain them in state/fixtures.
        rows = [{k: v for k, v in row.items() if k != 'imgSrc'}
                for row in payload['imprtnDsstrSirnList']]
        return rows, payload['totalCount']

    def list_files(self, file_id: str):
        payload = self._json(FILES_URL, {
            'fileId': file_id, 'atcflTaskColNm': '',
            'atcflSeTaskComCdNm': '', 'fileUploadType': '01',
        })
        if not isinstance(payload, list):
            raise CollectionError('invalid_attachment_list')
        return payload

    def download(self, url: str, target: Path, *, max_bytes=25 * 1024 * 1024):
        # A read timeout after headers/while streaming also retries the same asset.
        started = self.requests_made
        for attempt in range(self.attempts):
            remaining = self.attempts - (self.requests_made - started)
            if remaining <= 0:
                raise CollectionError('download_interrupted')
            response = self._request('GET', url, stream=True, _attempts=remaining)
            try:
                content_type = response.headers.get('Content-Type', '').split(';')[0].lower()
                if content_type not in {'image/png', 'image/jpeg', 'image/jpg', 'application/octet-stream'}:
                    raise CollectionError('non_image_response')
                size = 0
                with target.open('wb') as f:
                    for chunk in response.iter_content(64 * 1024):
                        size += len(chunk)
                        if size > max_bytes:
                            raise CollectionError('image_too_large')
                        f.write(chunk)
                    f.flush()
                    import os
                    os.fsync(f.fileno())
                return
            except requests.RequestException:
                if attempt + 1 == self.attempts:
                    raise CollectionError('download_interrupted') from None
                self.sleep(min(2 ** attempt, 30))
            finally:
                response.close()


def image_url(file_id: str, sequence: int) -> str:
    # These two required query arguments also occur in the existing 890 records.
    return DOWNLOAD_URL + '?' + urlencode({'atcflNo': file_id, 'atcflSeq': sequence})
