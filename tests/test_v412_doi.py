"""v4.12 修虫 P1-2：真实存在的 DOI 不能被判成「不存在」。写法再乱也要切对；切不准、查不了就说没核实成。"""
import urllib.error
import urllib.parse

import pytest

import council as C

REAL = '10.1038/s41586-020-2649-2'
PAREN = '10.1016/S0140-6736(20)30183-5'             # 本身带圆括号
BRACKET = '10.1002/[abc]def'                         # 本身带方括号
SICI = '10.1002/(SICI)1097-4571(199806)49:8<693::AID-ASI4>3.0.CO;2-O'   # 带尖括号、分号
REGISTERED = {REAL, PAREN, BRACKET, SICI}
BASE = 'Harris, C. R. et al. (2020). Array programming with NumPy. Nature. '
TEMPLATE = 'Harris, C. R., 2020, Array programming with NumPy, Nature, '


class Services:
    """假的 OpenAlex 和 DOI 注册中心。只有 REGISTERED 里的 DOI 存在；OpenAlex 只收录其中的 REAL、PAREN。"""

    def __init__(self, openalex_has=(REAL, PAREN), registry=None):
        self.queries, self.openalex_has = [], set(openalex_has)
        self.registry = REGISTERED if registry is None else registry   # None 以外的值：自定义；'down'：查不了
        self.registry_state = None

    def __call__(self, url, timeout=15):
        if '/works/doi:' in url:
            doi = urllib.parse.unquote(url.split('/works/doi:')[1])
            self.queries.append(doi)
            if doi in self.openalex_has:
                return {'title': 'Array programming with NumPy', 'publication_year': 2020, 'doi': 'https://doi.org/' + doi}
            raise urllib.error.HTTPError(url, 404, 'not found', None, None)
        if '/api/handles/' in url:
            doi = urllib.parse.unquote(url.split('/api/handles/')[1])
            if self.registry_state == 'down':
                raise urllib.error.URLError('offline')
            if self.registry_state == 'busy':
                raise urllib.error.HTTPError(url, 429, 'busy', None, None)
            if doi in self.registry:
                return {'responseCode': 1}
            raise urllib.error.HTTPError(url, 404, 'not found', None, None)
        return {'results': []}


def run(monkeypatch, line, **kw):
    service = Services(**kw)
    monkeypatch.setattr(C, '_get_json', service)
    return C.verify_ref(line), service


FORMS = [   # 清单里的 15 种，再加我们自己想到的
    BASE + 'https://doi.org/{d}',
    BASE + '[{d}](https://doi.org/{d})',
    BASE + '[https://doi.org/{d}](https://doi.org/{d})',
    BASE + '[链接](https://doi.org/{d})',
    BASE + 'doi:{d}|',
    BASE + '`{d}`',
    BASE + '**{d}**',
    BASE + '{d}】',
    BASE + '{d}、已核对',
    TEMPLATE + '{d}',
    TEMPLATE + '{d} [需核实]',
    TEMPLATE + '{d}[需核实]',
    TEMPLATE + '{d}（需核实）',
    TEMPLATE + 'DOI：{d}。',
    TEMPLATE + '{d} — [事实]',
    # 自己想到的
    BASE + '（{d}）',
    BASE + '({d})',
    BASE + 'doi:{d}, Nature',
    BASE + 'DOI: {d}.',
    BASE + 'https://doi.org/{d}?utm_source=newsletter&x=1',
    BASE + 'https://link.springer.com/article/{d}#Sec1',
    BASE + 'https://dx.doi.org/{d}。',
    BASE + '「{d}」',
    BASE + '『{d}』',
    BASE + '“{d}”',
    BASE + '‘{d}’。',
    BASE + '《{d}》',
    BASE + '<https://doi.org/{d}>',
    BASE + '{d};',
    BASE + '{d}需核实',
    BASE + '{d}。已核对',
    BASE + '`doi:{d}`',
    BASE + '**DOI：{d}**',
    BASE + '[{d}]',
    BASE + '(doi: {d}).',
    BASE + 'DOI：{d}　（需核实）',
]


@pytest.mark.parametrize('form', FORMS)
def test_the_real_doi_is_found_however_it_is_written(monkeypatch, form):
    (verdict, match), service = run(monkeypatch, form.format(d=REAL))
    assert verdict.startswith('✅'), (verdict, service.queries)
    assert service.queries[0] == REAL, service.queries


@pytest.mark.parametrize('doi', [PAREN, BRACKET, SICI])
@pytest.mark.parametrize('form', [BASE + '{d}', BASE + '({d})', BASE + '[doi]({d})'.replace('({d})', '(https://doi.org/{d})'),
                                  BASE + 'DOI：{d}。', TEMPLATE + '{d} [需核实]', BASE + '（{d}）'])
def test_dois_with_their_own_brackets_are_not_cut_short(monkeypatch, doi, form):
    (verdict, _), service = run(monkeypatch, form.format(d=doi))
    assert verdict.startswith('✅'), (verdict, service.queries)
    assert not verdict.startswith('❌')
    assert doi in service.queries


def test_fullwidth_digits_and_encoded_slash(monkeypatch):
    wide = REAL.translate({ord(c): ord(c) + 0xfee0 for c in '0123456789'})
    (verdict, _), service = run(monkeypatch, BASE + wide)
    assert verdict.startswith('✅') and service.queries == [REAL]
    (verdict, _), service = run(monkeypatch, BASE + 'https://doi.org/' + REAL.replace('/', '%2F'))
    assert verdict.startswith('✅')


def test_a_really_missing_doi_needs_the_registry_to_agree(monkeypatch):
    (verdict, _), service = run(monkeypatch, BASE + '10.9999/does-not-exist')
    assert verdict == '❌ 这个 DOI 不存在'


def test_a_doi_openalex_lacks_but_the_registry_knows_is_not_called_missing(monkeypatch):
    (verdict, _), _ = run(monkeypatch, BASE + SICI)
    assert verdict == '✅ DOI 存在'


@pytest.mark.parametrize('state', ['down', 'busy'])
def test_when_the_registry_cannot_answer_it_says_unverified(monkeypatch, state):
    service = Services()
    service.registry_state = state
    monkeypatch.setattr(C, '_get_json', service)
    verdict, _ = C.verify_ref(BASE + '10.9999/does-not-exist')
    assert verdict.startswith('—') and '不存在' not in verdict


def test_a_truncated_doi_is_never_called_missing(monkeypatch):
    (verdict, _), _ = run(monkeypatch, BASE + '10.1038/s41586-020-')
    assert verdict.startswith('—')


def test_rate_limit_and_network_errors_stay_unverified(monkeypatch):
    def busy(url, timeout=15):
        raise urllib.error.HTTPError(url, 429, 'slow down', None, None)
    monkeypatch.setattr(C, '_get_json', busy)
    assert C.verify_ref(BASE + REAL)[0] == '— 未能核验（网络）'
    monkeypatch.setattr(C, '_get_json', lambda url, timeout=15: (_ for _ in ()).throw(urllib.error.URLError('x')))
    assert C.verify_ref(BASE + REAL)[0] == '— 未能核验（网络）'


def test_a_doi_broken_across_lines_is_joined_before_checking():
    text = '【参考文献】\n1. ' + BASE + 'https://doi.org/10.1038/s41586-020-\n2649-2\n2. Kim, J. (2021). Another paper on thermal comfort. Build Env.\n'
    refs = C.extract_refs([text])
    assert refs[0].endswith(REAL), refs
    assert len(refs) == 2
    text = '【参考文献】\n- ' + BASE + 'DOI:\n10.1038/s41586-020-2649-2\n'
    assert C.extract_refs([text])[0].endswith(REAL)


def test_ordinary_list_items_are_not_glued_to_the_previous_reference():
    text = '【参考文献】\n1. ' + BASE + 'https://doi.org/10.1038/s41586-020-2649-2\n2. Kim, J. (2021). Another paper. Build Env.\n'
    assert len(C.extract_refs([text])) == 2
