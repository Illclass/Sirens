/* Information-sharing scope: no task assignment, completion tracking or reporting requests. */
if (state.informationVersion !== 1) {
  state.informationVersion = 1;
  state.mailQueue = [
    {
      id: 'info-1',
      ids: [9],
      subject: '[안전보건 정보 공유] 추락 사례와 동절기 유의사항',
      body: '안녕하세요.\n\n최근 안전보건 소식 중 추락 위험과 관련해 참고하실 내용을 공유드립니다.\n\n[주요 내용]\n개구부와 작업발판 주변의 추락 사례는 이동 경로와 작업 공간의 상태가 사고 위험에 영향을 줄 수 있음을 보여줍니다. 아래 내용은 시연용 사례를 바탕으로 정리했습니다.\n\n[유의할 점]\n동절기에는 결빙이나 미끄러운 바닥이 추락 위험과 함께 나타날 수 있습니다. 개구부·작업발판 주변 이동 시 이러한 조건에 유의하시기 바랍니다.\n\n[함께 참고할 사항]\n사례의 작업 환경이 각 현장과 다를 수 있습니다. 관련 법령과 사내 기준의 적용 범위는 원문 및 최신 기준을 참고해 주세요.\n\n이 메일은 안전보건 정보 공유용이며, 별도의 점검 결과나 회신을 요청하지 않습니다.',
      receiver: 'M5, M6',
      partner: partners[0],
      status: 'pending'
    }
  ];
  state.page = state.role === 'worker' ? 'inbox' : 'home';
}
if (!['home', 'news', 'report', 'compose', 'manage', 'inbox'].includes(state.page))
  state.page = state.role === 'worker' ? 'inbox' : 'home';
function informationInsight(n, p) {
  const topic = reportInsight(n, p).topic;
  const focus = {
    M1: '경영 관점에서 주목할 안전보건 변화',
    M2: '정책·제도 변화와 발표 맥락',
    M3: '협력업체와 함께 알아둘 안전 정보',
    M4: '작업자 건강과 보건 관련 유의사항',
    M5: '사고 예방 관점에서 주목할 위험요인',
    M6: '현장에 공유할 핵심 안전 메시지',
    M7: '다른 현장·그룹 사례에서 참고할 내용'
  }[p];
  const text = n.title + ' ' + n.body;
  let caution =
    '소식에 등장하는 대상과 조건이 모든 사업장에 동일하게 해당하는 것은 아닙니다. 발표 내용과 실제 적용 범위를 구분해 참고하세요.';
  if (/추락|개구부|떨어짐/.test(text))
    caution =
      '개구부·작업발판 주변에서는 이동 중에도 추락 위험이 있을 수 있습니다. 동절기의 결빙·미끄러짐이 겹치는 상황에 특히 유의할 필요가 있습니다.';
  else if (/한파|동절기|옥외|건강/.test(text))
    caution =
      '추운 시간대의 옥외작업과 장시간 노출은 건강 부담을 높일 수 있습니다. 체감온도와 작업 환경에 따라 위험 수준이 달라질 수 있다는 점을 참고하세요.';
  else if (/입법예고|개정/.test(text))
    caution =
      '입법예고나 개정안은 확정·시행된 의무와 다릅니다. 확정 여부, 시행일, 적용 대상이 구분되어 있는지 원문을 읽을 때 유의하세요.';
  else if (/수급|협력|도급/.test(text))
    caution =
      '원청과 협력업체의 작업 환경·역할이 다를 수 있습니다. 다른 업체의 사례를 그대로 일반화하지 않고 현장 조건과 함께 이해하는 것이 중요합니다.';
  else if (/SHE|우수사례/.test(text))
    caution =
      '우수사례의 효과는 작업 환경과 운영 조건에 따라 달라질 수 있습니다. 사례의 배경과 적용 조건을 함께 살펴보세요.';
  return { topic, focus, caution };
}

function prepareInformation(id) {
  const n = assignedNews().find((n) => n.id === id) || assignedNews()[0];
  const p = n.primary || 'M5';
  const r = informationInsight(n, p);
  state.mailQueue.push({
    id: 'info-' + Date.now(),
    ids: [n.id],
    subject: '[안전보건 정보 공유] ' + n.title,
    body: `안녕하세요.\n\n담당 분야와 관련해 참고하실 안전보건 소식을 공유드립니다.\n\n[주요 내용]\n${n.title}\n${n.body}\n\n[알아두면 좋은 유의사항]\n${r.caution}\n\n[출처 및 참고]\n${n.org} · ${n.date}\n${n.url || '시연용 사례 · 외부 원문 없음'}\n자료의 최신성과 적용 범위는 원문 및 관련 기준을 참고해 주세요.\n\n정보 공유 목적의 메일입니다. 별도의 점검 결과나 회신은 필요하지 않습니다.`,
    receiver: [p, ...n.refs.filter((x) => x !== p)].join(', '),
    partner: partners[0],
    status: 'pending'
  });
}

pageInbox = function () {
  return (
    intro(
      '받은 안전보건 정보',
      '함께 알아두면 좋은 소식과 유의사항입니다. 별도의 결과 제출은 필요하지 않습니다.'
    ) +
    partnerChooser() +
    `<section class="card"><details><summary>정기 안전보건 메일링</summary>${news
      .slice(0, 4)
      .map(
        (n) =>
          `<h3 style="margin-top:16px">${safe(n.title)}</h3><p class="small">${safe(n.body)}</p>`
      )
      .join('')}</details>${state.sent
      .filter((m) => m.informationOnly && m.partner === state.partner)
      .map(
        (m) =>
          `<details><summary>${safe(m.subject)}</summary><p class="article-body">${safe(m.body)}</p></details>`
      )
      .join('')}</section>`
  );
};
handleFlow = function (action) {
  if (action !== 'send') return;
  const q = state.mailQueue.find((q) => q.status === 'pending');
  if (!q) return;
  if (!el('q-approve').checked || !q.subject.trim() || !q.body.trim() || !q.receiver.trim()) {
    toast('수신자·제목·본문을 확인하고 승인 확인란에 체크하세요.');
    return;
  }
  state.sent.unshift({
    id: state.counter++,
    ids: q.ids,
    subject: q.subject,
    body: q.body,
    receiver: q.receiver,
    partner: q.partner,
    time: new Date().toLocaleString('ko-KR'),
    informationOnly: true
  });
  q.status = 'sent';
  state.page = 'manage';
  render();
  toast('소식을 공유했습니다.');
};
document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('.sidebottom').firstChild.textContent = '안전보건 정보 공유 시뮬레이션';
  el('app').addEventListener('click', (e) => {
    const b = e.target.closest('[data-info-page]');
    if (b) {
      state.page = b.dataset.infoPage;
      render();
    }
    if (e.target.closest('[data-info-action="new"]')) {
      startBlankShare();
    }
  });
  el('app').addEventListener('change', (e) => {
    if (e.target.id === 'info-news') {
      const id = +e.target.value;
      const old = state.mailQueue.find((q) => q.status === 'pending');
      if (old) old.status = 'replaced';
      prepareInformation(id);
      render();
    }
  });
  render();
  showPolicy();
});
// News digest only. No recommended work, action items or field-check instructions.

prepareInformation = function (id) {
  const n = assignedNews().find((n) => n.id === id) || assignedNews()[0];
  state.mailQueue.push({
    id: 'info-' + Date.now(),
    ids: [n.id],
    subject: '[안전보건 소식] ' + n.title,
    body: suggestedShareReason(n),
    receiver: [n.primary, ...n.refs]
      .filter(Boolean)
      .filter((x, i, a) => a.indexOf(x) === i)
      .join(', '),
    partner: partners[0],
    status: 'pending'
  });
};
document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    const b = e.target.closest('[data-share-news]');
    if (!b) return;
    state.mailQueue.filter((q) => q.status === 'pending').forEach((q) => (q.status = 'replaced'));
    prepareInformation(+b.dataset.shareNews);
    state.page = 'compose';
    render();
  });
});
/* One synthesized editorial report per recipient, not a stack of article summaries. */
const recipientNarratives = {
  M1: {
    headline: '안전보건 소식의 공통 흐름은 현장 예방과 경영 정보의 연결입니다',
    pick: [11, 1, 3, 13],
    paras: [
      '이번에 함께 읽어보면 좋은 소식은 동절기 예방 안내, 안전보건 제도 개정안, 경영 지표와 그룹 사례입니다. 각각 현장·제도·경영이라는 다른 관점의 자료지만, 안전보건 상황을 어떤 맥락으로 이해할 것인가라는 공통 주제로 묶을 수 있습니다.',
      '제공된 노동부 자료에는 동절기 위험과 취약현장 예방에 관한 내용이 등장합니다. 한편 경영계획·KPI 시연 소식에서는 미완료 개선조치와 점검 이행률이 다뤄집니다. 두 내용을 연결하면, 지표의 숫자뿐 아니라 그 시기에 어떤 위험이 커지고 있는지가 경영 관점에서 함께 알아둘 배경이라는 점이 드러납니다. 다만 이 자료만으로 당사의 위험 수준이나 성과를 판단할 수는 없습니다.',
      '입법예고 자료는 확정된 의무와 구분해서 읽어야 합니다. 제도 변화의 방향을 보여주는 자료라는 의미는 있지만, 곧바로 예산 증가나 경영 책임 변화가 확정됐다는 뜻은 아닙니다. 그룹 우수사례 역시 적용 환경에 따라 의미가 달라집니다. M1에게는 개별 사고의 세부 조치보다 정책·현장 위험·경영 지표가 어떤 관계를 가지는지가 이번 소식 묶음의 핵심입니다.'
    ]
  },
  M2: {
    headline: '동절기 예방 메시지와 제도 변화는 구분해서 함께 읽을 필요가 있습니다',
    pick: [1, 2, 3, 8],
    paras: [
      '노동부 동향 자료에서는 동절기 예방, 한파에 노출되는 작업자 보호, 산업안전 대응이 함께 나타납니다. 주제가 다르더라도 계절적 위험을 미리 인식하고 사고를 예방하려는 메시지라는 공통점이 있습니다. 정책·대외 동향을 담당하는 M2에게 우선 소개할 만한 소식입니다.',
      '반면 시행규칙 입법예고는 현장 예방 안내와 성격이 다릅니다. 예방 안내는 특정 시기와 대상에 관한 정보이고, 입법예고는 제도 변경을 위한 의견 수렴 단계입니다. 같은 안전보건 소식이라고 해서 모두 이미 시행된 기준으로 읽으면 발표의 의미가 달라질 수 있습니다.',
      '이번 자료를 종합하면, 계절 대응에 관한 정책 메시지와 제도 변화의 진행 상태를 나누어 이해하는 것이 중요합니다. 여러 발표가 비슷한 방향을 보인다는 해석은 가능하지만, 제공된 요약만으로 감독 강도가 전반적으로 높아졌다거나 모든 사업장에 새로운 의무가 생겼다고 단정할 근거는 없습니다.'
    ]
  },
  M3: {
    headline: '협력업체 관련 소식은 계약 관계보다 실제 작업 환경을 함께 볼 때 이해가 쉬워집니다',
    pick: [10, 9, 1],
    paras: [
      '협력업체 평가·보호구 관련 시연 소식과 추락 사례, 노동부 동절기 예방 안내를 함께 골랐습니다. M3의 담당 분야와 직접 연결되는 것은 협력업체 관련 내용이지만, 사고 사례와 계절 정보를 함께 읽으면 해당 정보가 등장한 배경도 이해할 수 있습니다.',
      '협력업체 시연 소식은 적격성 평가·계약·보호구 지급 기록을 다룹니다. 사이렌 시연 사례는 개구부와 작업발판 주변 위험을 보여줍니다. 두 자료는 서로 다른 사례이며 동일 사고의 원인과 결과를 입증하는 자료는 아닙니다. 다만 서류상 관리 정보와 현장의 작업 조건이 서로 다른 층위의 정보라는 점을 설명하는 데 도움이 됩니다.',
      '노동부 동절기 안내에 등장하는 결빙·화재·질식 등의 계절적 위험은 업체의 업무 종류와 작업 환경에 따라 관련성이 달라집니다. 따라서 이번 소식에서 M3가 알아둘 내용은 특정 업체에 문제가 있다는 결론이 아니라, 협력업체 정보를 이해할 때 작업 종류와 계절 조건도 중요한 배경이 된다는 점입니다.'
    ]
  },
  M4: {
    headline: '한파 관련 소식은 사고 예방뿐 아니라 작업자 건강의 관점에서도 읽을 만합니다',
    pick: [2, 12, 3],
    paras: [
      '이번에는 한파 대비 건강보호 발표와 옥외작업 보건관리 시연 사례, 시행규칙 입법예고를 함께 골랐습니다. M4에게는 사고 건수나 시설 정보보다 작업자의 노출 환경과 건강보호라는 공통 주제가 더 직접적인 연결점입니다.',
      '제공된 노동부 자료에서는 한파 시기 작업시간과 노동자 건강보호가 언급됩니다. 옥외작업 시연 사례에서도 작업시간·휴게시설·건강 이상 전달 체계가 등장합니다. 이를 함께 읽으면 추위는 단순한 불편이 아니라 작업 환경과 건강보호를 함께 이해해야 하는 요인이라는 메시지가 드러납니다. 시연 사례가 해당 정책의 실제 효과를 증명하는 것은 아닙니다.',
      '함께 제시한 입법예고는 제도 변화의 배경 정보입니다. 현재 자료에는 확정 조문과 시행 범위가 충분히 제시되어 있지 않으므로, 새로운 보건관리 의무가 확정됐다고 설명할 수는 없습니다. M4에게 이번 묶음은 작업자 건강 관련 발표와 제도 변경 논의를 서로 구분해 이해하는 데 의미가 있습니다.'
    ]
  },
  M5: {
    headline: '위험성평가 소식과 추락 사례를 함께 보면 계절적 위험의 의미가 더 분명해집니다',
    pick: [6, 9, 1, 3],
    paras: [
      '이번에 먼저 읽어보면 좋은 소식은 위험성평가 관련 발표, 개구부·작업발판 추락 시연 사례, 동절기 예방 안내입니다. 각각 제도·사례·계절이라는 다른 관점에서 안전 정보를 다루므로, 한 기사만 읽을 때보다 위험의 배경을 넓게 이해할 수 있습니다.',
      '제공된 노동부 자료는 위험성평가와 동절기 사고 예방을 다룹니다. 사이렌 시연 사례에서는 개구부와 작업발판 주변 위험이 등장합니다. 이 내용을 연결하면, 추락 위험은 작업 위치뿐 아니라 결빙·미끄러짐 같은 계절 조건과 함께 나타날 수 있다는 점이 M5에게 주목할 만합니다. 이는 자료를 연결한 설명이며, 해당 시연 사고가 실제로 결빙 때문에 발생했다는 뜻은 아닙니다.',
      '법령 소식도 서로 상태가 다릅니다. 원본 자료의 위험성평가 발표는 고시 관련 설명으로 제공되어 있고, 시행규칙 자료는 입법예고 단계로 소개되어 있습니다. 따라서 모두 같은 시점에 확정된 변경 사항으로 묶어서는 안 됩니다. 이번 자료에는 개정 전후 조문 전문이 없어 무엇이 새 의무가 됐는지까지 확정할 수는 없습니다.',
      'M5에게 이번 소식 묶음의 의미는 특정 업무를 바로 수행하라는 것이 아니라, 위험성평가라는 제도적 관점과 실제 사고 유형, 계절적 조건을 연결해서 이해하는 데 있습니다. 기사 각각의 제목보다 이 세 흐름이 함께 나타난다는 점을 중심으로 읽어볼 만합니다.'
    ]
  },
  M6: {
    headline: '여러 매체의 소식은 서로 다른 역할을 하며 하나의 안전 메시지를 구성합니다',
    pick: [5, 9, 6, 1],
    paras: [
      'M6에게는 노동부의 취약현장 관련 소식, 사이렌 시연 사례, 위험성평가 발표를 함께 골랐습니다. 비슷한 안전 이슈라도 정책 자료는 발표의 방향을, 사례 자료는 위험이 나타나는 장면을, 제도 자료는 내용을 이해하는 기준을 제공한다는 차이가 있습니다.',
      '취약현장 관련 제공 자료에는 끼임·부딪힘·떨어짐 등의 사고 유형이 등장하고, 사이렌 시연 사례는 추락 위험을 구체적인 작업 공간과 연결합니다. 노동부 동절기 안내까지 함께 읽으면 사고 유형만으로는 드러나지 않는 계절 조건이 추가됩니다. 이런 연결은 여러 소식을 이해하기 쉽게 설명하는 데 유용하지만, 서로 다른 자료를 같은 사고나 같은 현장의 이야기로 합쳐서는 안 됩니다.',
      '위험성평가 관련 발표는 이런 사례를 제도적 맥락에서 이해하게 해주는 자료입니다. M6가 알아둘 핵심은 자료마다 정보의 성격과 확실성이 다르다는 점입니다. 실제 발표와 시연 사례, 확정된 내용과 논의 중인 내용을 구분해야 소식의 의미가 과장되지 않습니다.'
    ]
  },
  M7: {
    headline: '그룹 우수사례는 정책·현장 소식과 함께 읽을 때 적용 배경이 보입니다',
    pick: [13, 1, 11],
    paras: [
      '그룹 SHE 우수사례 시연 소식과 동절기 예방 안내, 경영 지표 시연 소식을 함께 골랐습니다. M7에게는 개별 사례의 성과 자체보다 어떤 환경에서 나온 사례인지, 다른 현장의 소식과 어떤 공통점이 있는지가 흥미로운 부분입니다.',
      '그룹 사례는 적용 조건과 비용을 비교하는 상황을 다루고, 노동부 자료는 계절적 위험이라는 외부 환경을 보여줍니다. 두 자료를 함께 읽으면 같은 예방 방식도 작업 종류와 계절 조건에 따라 의미가 달라질 수 있다는 점이 드러납니다. 다만 제공 자료에는 실제 성과 수치나 비교 연구가 없으므로 특정 방식이 더 효과적이라고 판단할 수는 없습니다.',
      '경영 지표 시연 소식은 현장 이야기가 조직 차원에서 어떤 정보로 표현되는지 보여주는 보조 자료입니다. 이번 묶음에서 알아둘 내용은 우수사례를 단독 성공담으로 보기보다 정책 환경과 현장 조건, 성과 정보의 범위 안에서 이해할 수 있다는 점입니다.'
    ]
  }
};

document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    const b = e.target.closest('[data-share-report]');
    if (!b) return;
    const p = b.dataset.shareReport;
    const r = recipientNarratives[p];
    state.mailQueue.filter((q) => q.status === 'pending').forEach((q) => (q.status = 'replaced'));
    state.mailQueue.push({
      id: 'report-' + Date.now(),
      ids: r.pick,
      subject: '[담당자별 소식 리포트] ' + r.headline,
      body:
        '안녕하세요.\n\n' +
        p +
        ' 담당 분야와 관련된 소식을 종합해 공유드립니다.\n\n[함께 읽어볼 소식]\n' +
        r.pick
          .map((id) => news.find((n) => n.id === id))
          .filter(Boolean)
          .map((n) => n.title + ' (' + n.date + ')')
          .join('\n') +
        '\n\n[종합 분석]\n' +
        r.paras.join('\n\n') +
        '\n\n※ 제공 자료와 시연 사례를 기반으로 작성된 프로토타입 분석 예시입니다.',
      receiver: p,
      partner: partners[0],
      status: 'pending'
    });
    state.page = 'compose';
    render();
  });
});
// Comfortable writing layout: source context above, editor first, delivery alongside.

document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    if (e.target.closest('[data-mail-preview]')) {
      const q = state.mailQueue.find((q) => q.status === 'pending');
      if (!q) return;
      el('preview-recipients').textContent = '받는 사람: ' + q.receiver + ' · ' + q.partner;
      el('preview-subject').textContent = q.subject;
      el('preview-body').textContent = q.body;
      el('mail-preview-dialog').showModal();
    }
    if (e.target.closest('[data-close-preview]')) el('mail-preview-dialog').close();
  });
});
/* Personal news home: browser-local subscriptions and accessible layout editing. */
const homeWidgets = [
  {
    id: 'recommended',
    name: '내 담당 분야 소식',
    desc: '선택한 담당 분야와 관련된 소식',
    type: 'person'
  },
  {
    id: 'ministry',
    name: '고용노동부 동향',
    desc: '정부 발표와 안전보건 정책 소식',
    kind: '고용노동부'
  },
  { id: 'law', name: '입법예고', desc: '법령·제도 변경 논의와 발표', kind: '법령' },
  { id: 'news', name: '중대재해 Daily News', desc: '안전보건 뉴스와 현장 사례', kind: '뉴스' },
  { id: 'siren', name: '중대재해 사이렌', desc: '재해 사례와 사고 관련 정보', kind: '사이렌' },
  {
    id: 'winter',
    name: '동절기·건강 소식',
    desc: '한파·결빙·옥외작업 관련 내용',
    pattern: /동절기|한파|결빙|옥외|건강/
  },
  { id: 'saved', name: '저장한 소식', desc: '나중에 다시 읽고 싶은 소식', type: 'saved' }
];
state.homeLayout ??= ['recommended', 'ministry', 'law', 'siren'];
state.savedNews ??= [];
state.homePerson ??= 'M5';
state.homeEditing = false;
state.expandedWidgets ??= [];
function widgetNews(w) {
  let list =
    w.type === 'person'
      ? assignedNews().filter(
          (n) => n.primary === state.homePerson || n.refs.includes(state.homePerson)
        )
      : w.type === 'saved'
        ? news.filter((n) => state.savedNews.includes(n.id))
        : w.kind
          ? news.filter((n) => n.kind === w.kind)
          : news.filter((n) => w.pattern.test(n.title + ' ' + n.body));
  return list.sort((a, b) => b.date.localeCompare(a.date));
}

function widgetCatalog() {
  return homeWidgets
    .map(
      (w) =>
        `<div class="widget-option"><div><h3>${w.name}</h3><p class="small muted">${w.desc}</p></div><button class="button ${state.homeLayout.includes(w.id) ? '' : 'primary'}" data-home-toggle="${w.id}" aria-pressed="${state.homeLayout.includes(w.id)}">${state.homeLayout.includes(w.id) ? '구독 중 · 해제' : '구독하기'}</button></div>`
    )
    .join('');
}
document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('change', (e) => {
    if (e.target.id === 'home-person') {
      state.homePerson = e.target.value;
      render();
    }
  });
  el('app').addEventListener('click', (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    const d = button.dataset;
    if (d.homeAction === 'add') el('widget-dialog').showModal();
    if (d.homeAction === 'close') {
      el('widget-dialog').close();
      render();
    }
    if (d.homeAction === 'close-story') el('home-story-dialog').close();
    if (d.homeAction === 'edit') {
      state.homeEditing = !state.homeEditing;
      render();
    }
    if (d.homeToggle) {
      state.homeLayout = state.homeLayout.includes(d.homeToggle)
        ? state.homeLayout.filter((id) => id !== d.homeToggle)
        : [...state.homeLayout, d.homeToggle];
      persist();
      const id = d.homeToggle;
      el('widget-catalog').innerHTML = widgetCatalog();
      el('widget-catalog')
        .querySelector('[data-home-toggle="' + id + '"]')
        .focus();
    }
    if (d.homeRemove) {
      state.homeLayout = state.homeLayout.filter((id) => id !== d.homeRemove);
      render();
      toast('위젯 구독을 해제했습니다. 위젯 추가에서 다시 구독할 수 있습니다.');
    }
    if (d.homeMove) {
      const i = state.homeLayout.indexOf(d.homeMove),
        j = i + Number(d.direction);
      if (j < 0 || j >= state.homeLayout.length) {
        toast(j < 0 ? '첫 번째 위젯입니다.' : '마지막 위젯입니다.');
        return;
      }
      [state.homeLayout[i], state.homeLayout[j]] = [state.homeLayout[j], state.homeLayout[i]];
      render();
      document
        .querySelector(
          '[data-home-move="' + d.homeMove + '"][data-direction="' + d.direction + '"]'
        )
        ?.focus();
    }
    if (d.homeSave) {
      const id = +d.homeSave;
      state.savedNews = state.savedNews.includes(id)
        ? state.savedNews.filter((x) => x !== id)
        : [...state.savedNews, id];
      render();
    }
    if (d.homeOpen) {
      const n = news.find((n) => n.id === +d.homeOpen);
      el('home-story-title').textContent = n.title;
      el('home-story-meta').textContent = n.date + ' · ' + n.org;
      el('home-story-body').textContent = n.body;
      el('home-story-actions').innerHTML =
        `<button class="button primary" data-share-news="${n.id}">이 소식 보내기</button>${n.url ? `<a class="button" href="${safe(n.url)}" target="_blank" rel="noopener noreferrer">원문 보기</a>` : ''}`;
      el('home-story-dialog').showModal();
    }
    if (d.homeMore) {
      const w = homeWidgets.find((w) => w.id === d.homeMore);
      if (w.type === 'person') {
        state.person = state.homePerson;
        state.page = 'report';
      } else {
        openWidgetMore(w);
        return;
      }
      render();
    }
    persist();
  });
  el('widget-dialog')?.addEventListener('close', () => {
    if (state.page === 'home') render();
  });
});
/* Agent review is the permanent primary home section; subscriptions supplement it. */

state.agentReviewStep ??= null;
function agentReviewHome() {
  const pending = state.mailQueue.filter((q) => q.status === 'pending').length;
  const delivered = state.sent.filter((m) => m.informationOnly).length;
  const steps = [
    {
      title: '안전보건 정보 수집',
      time: '07:30',
      detail: `4개 정보원에서 ${news.length}개 소식을 준비했습니다.`,
      result:
        '제공된 원본 자료와 시연 소식을 모았습니다. 수집 결과는 전체 최신소식에서 확인할 수 있습니다.',
      page: 'news',
      action: '수집된 소식 보기'
    },
    {
      title: '소식 분류·관련 내용 분석',
      time: '07:50',
      detail: '소식의 주제와 담당 분야의 관련성을 정리했습니다.',
      result:
        '사고 사례·정부 동향·입법예고를 구분하고, 담당자별로 함께 읽을 자료를 선정했습니다. 실제 AI 분석이 아닌 시연 결과입니다.',
      page: 'report',
      action: '분석 리포트 검토'
    },
    {
      title: '담당자별 소식 리포트 작성',
      time: '08:10',
      detail: 'M1~M7에 맞는 소식과 종합 분석을 준비했습니다.',
      result:
        '여러 소식의 공통 흐름과 차이를 연결한 담당자별 분석 리포트입니다. 내용이 적절한지 리포트에서 검토할 수 있습니다.',
      page: 'report',
      action: '담당자별 리포트 보기'
    },
    {
      title: '정기 정보 메일링 발송',
      time: '08:20',
      detail: '설정된 협력업체 A·B에 정기 소식을 전달했습니다.',
      result:
        '정기 메일링은 정보 공유용이며 업무 요청을 생성하지 않습니다. 발송 내용은 이력에서 확인할 수 있습니다.',
      page: 'manage',
      action: '정기 메일 내용 확인'
    },
    {
      title: '개별 공유 메일 준비',
      time: '08:30',
      detail: pending
        ? `${pending}건의 수신자와 초안이 검토를 기다리고 있습니다.`
        : `현재 검토 대기 없음 · 개별 전달 ${delivered}건`,
      result: pending
        ? 'AI가 준비한 수신자·제목·본문을 확인하고 필요한 내용을 수정한 뒤 전달할 수 있습니다.'
        : '준비된 메일의 처리가 끝났습니다. 소식이나 리포트에서 새로운 공유 메일을 작성할 수 있습니다.',
      page: pending ? 'compose' : 'manage',
      action: pending ? '수신자·초안 검토' : '발송 이력 확인'
    }
  ];
  const selected = state.agentReviewStep === null ? null : steps[state.agentReviewStep];
  return `<section class="agent-home-fixed" aria-labelledby="agent-home-title"><div class="page-intro"><div><span class="micro agent-eyebrow">AGENT WORKSPACE</span><h1 id="agent-home-title">에이전트 업무 현황</h1><p class="lead">에이전트가 처리한 결과를 확인하고, 검토가 필요한 내용을 살펴보세요.</p></div><span class="badge gray">시연 데이터 · 2026.11.17</span></div><div class="agent-home-grid"><section class="card"><div class="between"><h2>에이전트가 한 일</h2><span class="micro muted">처리 결과를 눌러 확인</span></div><ul class="timeline">${steps.map((s, i) => `<li class="${i === 4 && pending ? 'progress' : ''}"><span class="stamp">${s.time}</span><span class="symbol">${i === 4 && pending ? '·' : '✓'}</span><button class="timeline-link" data-agent-step="${i}" aria-expanded="${state.agentReviewStep === i}"><strong>${s.title}</strong><span>${s.detail}</span></button><span class="status">${i === 4 && pending ? '검토 대기' : '완료'}</span></li>`).join('')}</ul>${selected ? `<div class="agent-result"><div class="between"><h3>${selected.title}</h3><button class="button sm" data-agent-close>닫기</button></div><p class="small">${selected.result}</p><button class="button" data-info-page="${selected.page}">${selected.action}</button></div>` : ''}<p class="footnote">실제 백그라운드 수집·AI·메일 연동 없이 처리 과정을 시뮬레이션합니다.</p></section><aside class="card agent-review-panel"><span class="badge ${pending ? 'gold' : 'green'}">${pending ? '사람의 검토가 필요합니다' : '메일 검토 대기 없음'}</span><h2>검토할 내용</h2><section class="section"><div class="between"><h3>수신자·공유 메일 초안</h3><strong>${pending}건</strong></div><p class="small">수신 대상과 소식의 정확성, 전달할 표현을 확인합니다.</p><button class="button primary w100" data-info-page="${pending ? 'compose' : 'manage'}">${pending ? '공유 메일 검토하기' : '발송 내용 확인하기'}</button></section><section class="section"><h3>담당자별 분석 내용</h3><p class="small">소식 선정과 종합 분석이 담당 분야에 맞는지 확인합니다.</p><button class="button w100" data-info-page="report">소식 리포트 검토하기</button></section><section class="section"><h3>수집 결과·발송 이력</h3><div class="group"><button class="button sm" data-info-page="news">수집 소식 ${news.length}건</button><button class="button sm" data-info-page="manage">개별 전달 ${delivered}건</button></div></section></aside></div></section>`;
}

document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    const step = e.target.closest('[data-agent-step]');
    if (step) {
      const i = +step.dataset.agentStep;
      state.agentReviewStep = state.agentReviewStep === i ? null : i;
      render();
      document.querySelector('[data-agent-step="' + i + '"]').focus();
    }
    if (e.target.closest('[data-agent-close]')) {
      state.agentReviewStep = null;
      render();
    }
  });
});
/* Home interests are explicitly chosen by the user, independent of their job. */
state.customHomeWidgets ??= [];
for (const w of state.customHomeWidgets)
  if (!homeWidgets.some((x) => x.id === w.id)) homeWidgets.push(w);
const autoWidgetIndex = homeWidgets.findIndex((w) => w.id === 'recommended');
if (autoWidgetIndex >= 0) homeWidgets.splice(autoWidgetIndex, 1);
state.homeLayout = state.homeLayout.filter((id) => id !== 'recommended');
const baseWidgetNews = widgetNews;
widgetNews = function (w) {
  if (!w.custom) return baseWidgetNews(w);
  const words = w.keywords
    .split(/[,，]/)
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  return news
    .filter(
      (n) =>
        (!w.sources.length || w.sources.includes(n.kind)) &&
        (!words.length ||
          words.some((word) => (n.title + ' ' + n.body).toLowerCase().includes(word)))
    )
    .sort((a, b) => b.date.localeCompare(a.date));
};

function customHomeForm() {
  return `<section class="custom-widget-form"><h3>내 관심사로 위젯 만들기</h3><p class="small muted">키워드와 정보원을 직접 정하세요. 담당 분야와 관계없이 원하는 소식을 모읍니다.</p><label for="custom-widget-name">위젯 이름</label><input class="input" id="custom-widget-name" placeholder="예: 내가 보는 추락·보호구 소식" maxlength="50"><label for="custom-widget-keywords">관심 키워드 · 쉼표로 구분</label><input class="input" id="custom-widget-keywords" placeholder="예: 추락, 보호구, 안전대" maxlength="200"><p class="micro muted">입력한 단어 중 하나라도 제목·본문에 포함된 소식을 표시합니다. 비워두면 선택한 정보원의 모든 소식을 표시합니다.</p><label>보고 싶은 정보원</label><div class="group">${[
    ['뉴스', '중대재해 Daily News'],
    ['법령', '입법예고'],
    ['사이렌', '중대재해 사이렌'],
    ['고용노동부', '고용노동부 동향']
  ]
    .map(
      ([v, t]) =>
        `<label class="source-choice"><input type="checkbox" name="custom-source" value="${v}" checked>${t}</label>`
    )
    .join(
      ''
    )}</div><p id="custom-widget-error" role="status" class="small" style="color:#a90020"></p><button class="button primary" data-create-custom-widget>이 위젯 홈에 추가</button></section>`;
}
const existingCatalog = widgetCatalog;
widgetCatalog = function () {
  return existingCatalog() + customHomeForm();
};

document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    if (!e.target.closest('[data-create-custom-widget]')) return;
    const name = el('custom-widget-name').value.trim(),
      keywords = el('custom-widget-keywords').value.trim();
    const sources = [...document.querySelectorAll('input[name="custom-source"]:checked')].map(
      (n) => n.value
    );
    if (!name || !sources.length) {
      el('custom-widget-error').textContent = !name
        ? '위젯 이름을 입력해 주세요.'
        : '정보원을 하나 이상 선택해 주세요.';
      return;
    }
    const w = {
      id: 'custom-' + Date.now(),
      name,
      desc:
        (keywords ? '키워드: ' + keywords : '선택한 정보원의 모든 소식') +
        ' · ' +
        sources.join(', '),
      custom: true,
      keywords,
      sources
    };
    state.customHomeWidgets.push(w);
    homeWidgets.push(w);
    state.homeLayout.push(w.id);
    persist();
    el('widget-dialog').close();
    render();
    toast('내 관심사 위젯을 홈에 추가했습니다.');
  });
});
/* Drag sorting is scoped to subscription widgets, never the agent review area. */

let draggedWidget = null,
  keyboardWidget = null;
function moveHomeWidget(source, target, after) {
  const from = state.homeLayout.indexOf(source);
  if (from < 0 || !state.homeLayout.includes(target) || source === target) return;
  const list = state.homeLayout.filter((id) => id !== source);
  const to = list.indexOf(target) + (after ? 1 : 0);
  list.splice(to, 0, source);
  state.homeLayout = list;
  persist();
}
function clearDragMarkers() {
  document
    .querySelectorAll('.drop-before,.drop-after,.widget-dragging')
    .forEach((n) => n.classList.remove('drop-before', 'drop-after', 'widget-dragging'));
}
document.addEventListener('DOMContentLoaded', () => {
  const app = el('app');
  app.addEventListener('dragstart', (e) => {
    const handle = e.target.closest('[data-widget-drag]');
    if (!handle) return;
    draggedWidget = handle.dataset.widgetDrag;
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', draggedWidget);
    handle.closest('[data-widget-id]').classList.add('widget-dragging');
  });
  app.addEventListener('dragover', (e) => {
    const card = e.target.closest('.personal-home [data-widget-id]');
    if (!card || !draggedWidget || card.dataset.widgetId === draggedWidget) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
    document
      .querySelectorAll('.drop-before,.drop-after')
      .forEach((n) => n.classList.remove('drop-before', 'drop-after'));
    const rect = card.getBoundingClientRect();
    card.classList.add(e.clientY > rect.top + rect.height / 2 ? 'drop-after' : 'drop-before');
  });
  app.addEventListener('drop', (e) => {
    const card = e.target.closest('.personal-home [data-widget-id]');
    if (!card || !draggedWidget) return;
    e.preventDefault();
    const id = draggedWidget;
    const rect = card.getBoundingClientRect();
    moveHomeWidget(id, card.dataset.widgetId, e.clientY > rect.top + rect.height / 2);
    draggedWidget = null;
    clearDragMarkers();
    render();
    document.querySelector('[data-widget-drag="' + id + '"]')?.focus();
    toast('위젯 배치를 저장했습니다.');
  });
  app.addEventListener('dragend', () => {
    draggedWidget = null;
    clearDragMarkers();
  });
  app.addEventListener('keydown', (e) => {
    const handle = e.target.closest('[data-widget-drag]');
    if (!handle) return;
    const id = handle.dataset.widgetDrag;
    if (e.key === ' ' || e.key === 'Enter') {
      e.preventDefault();
      keyboardWidget = keyboardWidget === id ? null : id;
      handle.setAttribute('aria-pressed', String(keyboardWidget === id));
      toast(
        keyboardWidget ? '방향키로 이동하고 스페이스 키로 완료하세요.' : '배치를 저장했습니다.'
      );
      return;
    }
    if (e.key === 'Escape') {
      keyboardWidget = null;
      handle.setAttribute('aria-pressed', 'false');
      return;
    }
    if (
      keyboardWidget !== id ||
      !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)
    )
      return;
    e.preventDefault();
    const i = state.homeLayout.indexOf(id),
      dir = ['ArrowLeft', 'ArrowUp'].includes(e.key) ? -1 : 1,
      j = i + dir;
    if (j < 0 || j >= state.homeLayout.length) return;
    moveHomeWidget(id, state.homeLayout[j], dir > 0);
    render();
    const next = document.querySelector('[data-widget-drag="' + id + '"]');
    next?.focus();
    next?.setAttribute('aria-pressed', 'true');
  });
});

function openWidgetMore(w) {
  const list = widgetNews(w);
  let dialog = document.getElementById('widget-more-dialog');
  if (!dialog) {
    dialog = document.createElement('dialog');
    dialog.id = 'widget-more-dialog';
    dialog.className = 'mail-preview-dialog';
    dialog.setAttribute('aria-labelledby', 'widget-more-title');
    document.body.appendChild(dialog);
  }
  dialog.innerHTML = `<div class="between"><h2 id="widget-more-title">${safe(w.name)}</h2><button class="button sm" data-dismiss-widget-more>닫기</button></div><p class="small muted">전체 ${list.length}건 · 게시일 최신순</p>${list.map((n) => `<article class="widget-story"><p class="micro muted">${n.date} · ${safe(n.org)}</p><h3 style="line-height:1.7">${safe(n.title)}</h3><p class="small">${safe(n.body)}</p><div class="group"><button class="button sm" data-more-share="${n.id}">이 소식 보내기</button>${n.url ? `<a class="button sm" href="${safe(n.url)}" target="_blank" rel="noopener noreferrer">원문 보기</a>` : ''}</div></article>`).join('') || '<p class="empty">현재 표시할 소식이 없습니다.</p>'}`;
  dialog.onclick = (e) => {
    if (e.target.closest('[data-dismiss-widget-more]')) dialog.close();
    const b = e.target.closest('[data-more-share]');
    if (b) {
      dialog.close();
      state.mailQueue.filter((q) => q.status === 'pending').forEach((q) => (q.status = 'replaced'));
      prepareInformation(+b.dataset.moreShare);
      state.page = 'compose';
      render();
    }
  };
  dialog.showModal();
}
/* Mail delivery is addressed only to the entered internal recipients. */

handleFlow = function (action) {
  if (action !== 'send') return;
  const q = state.mailQueue.find((q) => q.status === 'pending');
  if (!q) return;
  if (!el('q-approve').checked || !q.subject.trim() || !q.body.trim() || !q.receiver.trim()) {
    toast('수신자·제목·본문을 확인하고 승인 확인란에 체크하세요.');
    return;
  }
  state.sent.unshift({
    id: state.counter++,
    ids: q.ids,
    subject: q.subject,
    body: q.body,
    receiver: q.receiver,
    time: new Date().toLocaleString('ko-KR'),
    informationOnly: true
  });
  q.status = 'sent';
  delete q.partner;
  state.page = 'manage';
  render();
  toast('선택한 수신자에게 소식을 공유했습니다.');
};

document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    if (e.target.closest('[data-mail-preview]')) {
      const q = state.mailQueue.find((q) => q.status === 'pending');
      if (q) el('preview-recipients').textContent = '받는 사람: ' + q.receiver;
    }
  });
});
/* Demo login and profile. Viewer shares the information experience, without sending. */
state.demoUser ??= null;
state.loginError = '';
const accounts = {
  sender: {
    id: 'sender',
    name: '기획담당자',
    email: 'planner@sirens.example',
    permission: 'sender',
    person: 'M5'
  },
  reader: {
    id: 'reader',
    name: '담당자',
    email: 'reader@sirens.example',
    permission: 'reader',
    person: 'M3'
  }
};
// Update legacy default display names while preserving personal names.
for (const [id, oldName] of [
  ['reader', '정보 열람자'],
  ['sender', '발송 담당자']
]) {
  for (const profile of [state.profiles?.[id], state.demoUser?.id === id && state.demoUser]) {
    if (profile && profile.name === oldName) profile.name = accounts[id].name;
  }
}
function canSend() {
  return state.demoUser?.permission === 'sender';
}
const localWorkspaceKeys = [
  'homeLayout',
  'customHomeWidgets',
  'savedNews',
  'homePerson',
  'expandedWidgets',
  'person'
];
state.userWorkspaces ??= {};
function saveUserWorkspace() {
  if (state.demoUser)
    state.userWorkspaces[state.demoUser.id] = Object.fromEntries(
      localWorkspaceKeys.map((k) => [k, JSON.parse(JSON.stringify(state[k] ?? null))])
    );
}
function loginDemo(id) {
  saveUserWorkspace();
  state.demoUser = { ...accounts[id], ...(state.profiles?.[id] || {}) };
  const saved = state.userWorkspaces[id];
  if (saved) Object.assign(state, saved);
  else
    Object.assign(state, {
      homeLayout: ['ministry', 'law', 'siren'],
      customHomeWidgets: [],
      savedNews: [],
      homePerson: state.demoUser.person,
      expandedWidgets: [],
      person: state.demoUser.person
    });
  homeWidgets.splice(0, homeWidgets.length, ...homeWidgets.filter((w) => !w.custom));
  for (const w of state.customHomeWidgets) homeWidgets.push(w);
  state.role = 'planner';
  state.page = 'home';
  render();
}

const agentBeforeAccess = agentReviewHome;
agentReviewHome = function () {
  let html = agentBeforeAccess();
  if (canSend()) return html;
  html = html.replace(
    /<aside class="card agent-review-panel">[\s\S]*?<\/aside>/,
    `<aside class="card"><span class="badge gray">정보 열람</span><h2 style="margin-top:16px">나를 위해 준비된 소식</h2><p class="small">에이전트의 수집·분석 결과와 내 분야의 리포트를 확인하세요.</p><button class="button primary w100" data-info-page="report">담당자별 소식 리포트</button><div class="line"></div><button class="button w100" data-info-page="inbox">받은 소식 보기</button></aside>`
  );
  html = html.replace(/<li class="[^"]*">(?:(?!<li)[\s\S])*?개별 공유 메일 준비[\s\S]*?<\/li>/, '');
  return html;
};
const mailViews = [
  ['inbox', '받은 소식'],
  ['compose', '정보 공유'],
  ['manage', '발송 이력']
];

function startBlankShare() {
  for (const draft of state.mailQueue) if (draft.status === 'pending') draft.status = 'replaced';
  state.page = 'compose';
  render();
}

const flowBeforeAccess = handleFlow;
handleFlow = function (a) {
  if (!canSend()) {
    toast('이 계정은 정보를 열람하는 계정입니다.');
    return;
  }
  flowBeforeAccess(a);
};
const widgetMoreBeforeAccess = openWidgetMore;
openWidgetMore = function (w) {
  widgetMoreBeforeAccess(w);
  if (!canSend()) document.querySelectorAll('[data-more-share]').forEach((n) => n.remove());
};
document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    const login = e.target.closest('[data-demo-login]');
    if (login) {
      loginDemo(login.dataset.demoLogin);
      return;
    }
    if (e.target.closest('[data-demo-logout]')) {
      saveUserWorkspace();
      state.demoUser = null;
      state.page = 'home';
      persist();
      render();
    }
    if (!canSend())
      document
        .querySelectorAll('[data-share-news],[data-share-report],[data-more-share]')
        .forEach((n) => n.remove());
  });
  el('app').addEventListener('submit', (e) => {
    if (e.target.id !== 'profile-form') return;
    e.preventDefault();
    const name = el('profile-name').value.trim();
    if (!name) {
      el('profile-name').setCustomValidity('이름을 입력해 주세요.');
      el('profile-name').reportValidity();
      return;
    }
    Object.assign(state.demoUser, {
      name,
      email: el('profile-email').value.trim(),
      person: el('profile-person').value,
      mailing: el('profile-mailing').checked
    });
    state.person = state.demoUser.person;
    state.profiles ??= {};
    state.profiles[state.demoUser.id] = { ...state.demoUser };
    render();
    toast('내 정보와 수신 설정을 저장했습니다.');
  });
  render();
});
