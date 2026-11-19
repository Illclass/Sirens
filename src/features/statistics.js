// Source rows store current and previous cumulative counts for the same quarter.
let periodKey = '2026-3',
  breakdown = '업종',
  scaleGroup = '규모';
const quarterNumbers = (year) =>
  Object.keys(officialQuarters)
    .filter((k) => k.startsWith(year + '-'))
    .map((k) => Number(k.split('-')[1]));
const scaleLabels = {
  규모: '제조업 · 근로자수',
  '건설업(공사금액)': '건설업 · 공사금액',
  '기타 업종': '기타 · 근로자수'
};
function choiceLabel(name, value) {
  if (name === 'scale') return scaleLabels[value];
  return name === 'quarter' ? `${value}분기 · 1~${value * 3}월` : value;
}
function periodChoices(name, values, selected) {
  return values
    .map((value) => {
      const text = choiceLabel(name, value);
      return `<label><input type="radio" name="${name}" value="${value}" ${value == selected ? 'checked' : ''}><span>${text}</span></label>`;
    })
    .join('');
}
function periodPicker(name, label, values, selected) {
  const text = choiceLabel(name, selected);
  return `<div class="period-field"><span id="period-${name}">${label}</span><details><summary aria-labelledby="period-${name} value-${name}"><span id="value-${name}">${text}</span></summary><div class="period-options" role="radiogroup" aria-labelledby="period-${name}">${periodChoices(name, values, selected)}</div></details></div>`;
}
const statChange = (a, b, unit) =>
  a === b
    ? '전년과 동일'
    : `${Math.abs(a - b)}${unit} ${a > b ? '증가' : '감소'}${b ? ' (' + ((Math.abs(a - b) * 100) / b).toFixed(1) + '%)' : ''}`;
function comparisonMetric(title, current, previous, unit, year) {
  const peak = Math.max(current, previous, 1);
  return `<article class="comparison-metric"><h3>${title}</h3><div class="metric-value">${current}<small>${unit}</small></div><p>전년 동기 대비 <strong class="${current > previous ? 'metric-rise' : ''}">${statChange(current, previous, unit)}</strong></p><div class="metric-series">${[
    [year, current],
    [year - 1, previous]
  ]
    .map(
      ([y, v]) =>
        `<div><span>${y}년</span><i aria-hidden="true"><b style="width:${(v / peak) * 100}%"></b></i><strong>${v}${unit}</strong></div>`
    )
    .join('')}</div></article>`;
}
function distributionCharts(rows) {
  const increases = rows
    .filter(([, current, previous]) => current > previous)
    .sort((a, b) => b[1] - b[2] - (a[1] - a[2]));
  function ranking(items, growth) {
    const amount = ([, current, previous]) => (growth ? current - previous : current);
    const peak = Math.max(1, ...items.map(amount));
    return items.map((row) => {
      const [name, current, previous] = row;
      return `<li><div class="dist-label"><strong>${name}</strong><b>${growth ? '+' : ''}${amount(row)}건</b></div><div class="dist-track" aria-hidden="true"><i style="width:${(100 * amount(row)) / peak}%"></i></div><small>${growth ? `전년 ${previous}건 → 조회 기간 ${current}건` : `전년 동기 ${previous}건`}</small></li>`;
    });
  }
  function list(items, growth) {
    const lines = ranking(items, growth);
    if (!lines.length) return '<p>전년 동기보다 발생 건수가 증가한 항목이 없습니다.</p>';
    return `<ol>${lines.slice(0, 5).join('')}</ol>${lines.length > 5 ? `<details><summary>나머지 ${lines.length - 5}개 항목</summary><ol start="6">${lines.slice(5).join('')}</ol></details>` : ''}`;
  }
  return `<div class="dist-charts"><section><h3>발생 건수 순위</h3>${list(rows, false)}</section><section><h3>전년 대비 증가 순위</h3>${list(increases, true)}</section></div>`;
}
function statisticsPage() {
  const [year, q] = periodKey.split('-'),
    data = officialQuarters[periodKey];
  const [count, prev, deaths, prevDeaths] = data.total;
  const sorted = (rows) => [...rows].sort((a, b) => b[1] - a[1]);
  const type = sorted(data['유형'])[0];
  const rise = [...data['유형']].sort((a, b) => b[1] - b[2] - (a[1] - a[2]))[0];
  const values = sorted(data[breakdown === '규모' ? scaleGroup : breakdown]);
  const label = `${year}년 1~${q * 3}월`;
  return `<section class="official-stats"><h1 class="visually-hidden">재해 통계</h1>
  <div class="stats-period-bar"><form id="official-period">${periodPicker('year', '연도', ['2026', '2025', '2024'], year)}${periodPicker('quarter', '누적 분기', quarterNumbers(year), q)}<button type="button" class="button" data-stat-download aria-label="통계 데이터 다운로드" title="통계 데이터 다운로드">${figmaIcon('download')}</button></form></div>
  <section class="stat-insight"><div class="insight-layout">
  <div class="insight-bubble"><h2>AI 요약</h2>
  <h3 class="insight-lead">${rise[1] > rise[2] ? `사망사고는 ${count < prev ? '줄었지만' : count > prev ? '늘었고' : '전년과 같았고'},<br> ${rise[0]} 사고는 늘었습니다.` : `발생 건수가 가장 많은 사고 유형은 ${type[0]}입니다.`}</h3>
  <p>${label} 사망사고는 ${count === prev ? '전년 동기와 같았습니다' : `전년 동기보다 ${((Math.abs(count - prev) * 100) / prev).toFixed(1)}% ${count > prev ? '증가' : '감소'}했습니다`}. 가장 많이 발생한 유형은 <strong>${type[0]}(${type[1]}건)</strong>${rise[1] > rise[2] ? `이고, 증가 폭이 가장 큰 유형은 <strong>${rise[0]}(전년 ${rise[2]}건 → 조회 기간 ${rise[1]}건)</strong>입니다.` : '입니다. 전년 동기보다 건수가 증가한 유형은 없습니다.'}</p>
  <section class="stat-season"><h3>날씨별 현장 위험 <small>11월</small></h3><dl>${[
    [
      '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',
      '건조한 날 · 화재',
      '난방기 주변 가연물과 화기 작업 구역의 화재 위험'
    ],
    [
      '<path d="M10 14.5V5a2.5 2.5 0 0 1 5 0v9.5a5 5 0 1 1-5 0ZM12.5 8v9M17 7h3m-3 4h2"/>',
      '한파 · 밀폐 공간',
      '환기가 줄어든 밀폐 작업장의 산소결핍 위험'
    ],
    [
      '<path d="M6 14a4 4 0 0 1-1-7.9 6 6 0 0 1 11.4-1A4.5 4.5 0 1 1 18 14ZM8 17l-2 4m7-4-2 4m7-4-2 4"/>',
      '눈·비 뒤 영하권 · 결빙',
      '젖은 발판과 옥외 통로의 결빙·미끄러짐 위험'
    ]
  ]
    .map(
      ([icon, condition, risk]) =>
        `<div class="weather-item"><dt><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${icon}</svg>${condition}</dt><dd>${risk}</dd></div>`
    )
    .join('')}</dl></section></div></div></section>
  <section class="metric-summary"><header><h2>사망사고 발생 현황</h2><small>${label} 누적</small></header><div class="metric-pair">${comparisonMetric('사망사고 발생', count, prev, '건', year)}${comparisonMetric('사망자 수', deaths, prevDeaths, '명', year)}</div></section>
  <div class="stats-distribution-area">
  <section class="stat-distribution"><header><div><h2>사망사고 발생 분포</h2><small>${label} · 발생건수 기준</small></div></header><div class="break-tabs" role="group" aria-label="사망사고 분포 기준">${['업종', '유형', '규모', '지역'].map((k) => `<button data-breakdown="${k}" aria-pressed="${k === breakdown}">${k}별</button>`).join('')}</div>
  ${breakdown === '규모' ? periodPicker('scale', '집계 기준', Object.keys(scaleLabels), scaleGroup) : ''}
  ${distributionCharts(values)}</section>

  </div>
  </section>`;
}
function closePeriodMenus(except) {
  document.querySelectorAll('.official-stats .period-field details[open]').forEach((menu) => {
    if (menu !== except) menu.open = false;
  });
}
document.addEventListener('click', (e) => {
  const menu = e.target.closest('.official-stats .period-field details');
  closePeriodMenus(menu);
  if (!e.target.matches('.official-stats .period-field input[type=radio]')) return;
  const input = e.target,
    form = input.form;
  if (input.name === 'scale') {
    scaleGroup = input.value;
    render();
    document.querySelector('#value-scale').closest('summary').focus();
    return;
  }
  menu.querySelector('summary span').textContent = input.nextElementSibling.textContent;
  if (input.name === 'year') {
    const quarters = quarterNumbers(input.value);
    const selected = Math.min(Number(form.elements.quarter.value), Math.max(...quarters));
    const quarterMenu = form.querySelector('#value-quarter').closest('details');
    quarterMenu.querySelector('.period-options').innerHTML = periodChoices(
      'quarter',
      quarters,
      selected
    );
    quarterMenu.querySelector('summary span').textContent =
      quarterMenu.querySelector(':checked + span').textContent;
  }
  periodKey = form.elements.year.value + '-' + form.elements.quarter.value;
  render();
  document
    .getElementById('value-' + input.name)
    .closest('summary')
    .focus();
});
document.addEventListener('focusin', (e) =>
  closePeriodMenus(e.target.closest('.official-stats .period-field details'))
);
document.addEventListener('keydown', (e) => {
  const menu = e.target.closest('.official-stats .period-field details[open]');
  if (menu && e.key === 'Escape') {
    menu.open = false;
    menu.querySelector('summary').focus();
    e.preventDefault();
  }
});
document.addEventListener('click', (e) => {
  if (e.target.closest('[data-stat-download]')) {
    downloadPdf('재해 통계', `SIRENS-statistics-${periodKey}`, statisticsDownloads);
    return;
  }
  const button = e.target.closest('[data-breakdown]');
  if (!button) return;
  breakdown = button.dataset.breakdown;
  render();
  document.querySelector('[data-breakdown][aria-pressed=true]').focus();
});
