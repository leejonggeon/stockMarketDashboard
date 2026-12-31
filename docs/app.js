let dashboardData = null;
let chart = null;
let currentMarket = 'KOSPI';
let currentInvestor = 'foreign';
let currentSide = 'buy';
let volumeDate;
const chartPanel = document.getElementById('chart-panel');

async function loadData() {
  const res = await fetch('./data.json', { cache: 'no-store' });
  dashboardData = await res.json();
  if (!res.ok || !dashboardData?.markets?.KOSPI || !dashboardData?.markets?.KOSDAQ) throw new Error('시장별 자료 없음');
  volumeDate = Object.values(dashboardData.volumes || {}).map(v => v?.days?.at(-1)).filter(Boolean).sort().at(-1);
  const flowRows = Object.values(dashboardData.markets).flatMap(groups => Object.values(groups).flat());
  const flowSource = flowRows.some(row => row.flow_confirmed)
    ? `${dashboardData.flow_trade_date} 일별 집계${flowRows.every(row => row.flow_confirmed) ? '' : '(일부 장중 추정)'}`
    : 'KIS 장중 가집계(추정)';
  document.getElementById('flow-basis').textContent =
    `수급 기준: ${flowSource} · ${dashboardData.flow_fetched_at ? dashboardData.flow_fetched_at + ' 조회' : '조회 시각 정보 없음'}`;
  document.getElementById('volume-basis').textContent =
    `거래량 기준: ${volumeDate ? volumeDate + ' 마감' : '자료 없음'} · 갱신일 ${dashboardData.generated_at}`;
  render();
  renderHighlights();
  renderSignalStats();
}

function jointRows(groups, side) {
  const sign = side === 'sell' ? -1 : 1;
  const byCode = new Map();
  for (const investor of ['foreign', 'institution']) {
    for (const row of groups[`${investor}_net_${side}`] || []) {
      const amounts = [row.foreign_eok, row.institution_eok];
      if (amounts.every(v => Number.isFinite(v) && sign * v > 0)) {
        byCode.set(row.code, {...row, net_amount_eok: sign * Math.min(...amounts.map(Math.abs))});
      }
    }
  }
  return [...byCode.values()].sort((a, b) => sign * (b.net_amount_eok - a.net_amount_eok) || a.code.localeCompare(b.code)).slice(0, 30);
}

function updateJointCount(groups) {
  const count = document.createElement('span');
  count.className = 'tab-count';
  count.textContent = jointRows(groups, currentSide).length;
  document.querySelector('#investors [data-investor="joint"]').replaceChildren('동시 ', count);
}

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function externalLink(className, label, href) {
  const link = el('a', className, label);
  link.href = href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

function stockLink({ code, name }) {
  const link = externalLink('stock-link', name, `https://stock.naver.com/domestic/stock/${encodeURIComponent(code)}/price`);
  link.title = '네이버페이 증권에서 보기(새 탭)';
  return link;
}

function articleLink(article) {
  const label = `${article.title} (${article.date.slice(5)})`;
  return /^https?:\/\//i.test(article.link) ? externalLink('', label, article.link) : label;
}

function signed(value, digits) {
  const text = value.toLocaleString('ko-KR', { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return el('span', value > 0 ? 'up' : value < 0 ? 'down' : '', `${value > 0 ? '+' : ''}${text}`);
}

function streakText(item, direction) {
  if (!(item.joint_days >= 2)) return '';
  return `동시 ${direction} ${item.joint_days}일${item.joint_days_capped ? ' 이상' : '째'}`;
}

function turnoverShare(amount, turnover) {
  return Number.isFinite(amount) && turnover > 0 ? `${(Math.abs(amount) / turnover * 100).toFixed(1)}%` : '';
}

function breakoutNotes(code) {
  const breakout = dashboardData.breakouts?.[code];
  if (!breakout || breakout.date !== volumeDate) return [];
  return breakout.signals.map(({ kind, side, date, price, kept }) => {
    const up = side === 'up';
    const extreme = up ? '신고가' : '신저가';
    const text = {
      pivot: () => `${up ? '전고점 돌파' : '전저점 붕괴'} (${date.slice(5)} ${price.toLocaleString('ko-KR')}원)`,
      day60: () => `60일 ${extreme}`,
      week52: () => `52주 ${extreme}${kept ? ' 유지' : ''}`,
    }[kind]();
    return el('small', `breakout ${side}`, text);
  });
}

function reportContent(report) {
  if (!report) return ['조회 실패'];
  if (!report.total) return ['최근 180일 리포트 없음'];
  if (!report.recent) return ['최근 30일 리포트 없음'];
  const parts = [`목표가 상향 ${report.up}곳 · 하향 ${report.down}곳`];
  if (report.suspect) parts.push(` · 급변 ${report.suspect}곳 확인 필요`);
  const up = report.latest_up;
  if (up) parts.push(el('small', '', `${up.broker} ${up.old.toLocaleString('ko-KR')}→${up.new.toLocaleString('ko-KR')}원 (${up.date.slice(5)})`));
  return parts;
}

function newsContent(news) {
  if (!news) return ['조회 실패'];
  const parts = news.positive
    ? [articleLink(news.positive), ...(news.positive_count > 1 ? [` 외 ${news.positive_count - 1}건`] : [])]
    : ['호재성 기사 후보 없음'];
  if (news.truncated) parts.push(el('small', '', '기사가 많아 3일 전체를 확인하지 못했습니다'));
  return parts;
}

function highlightCard(card) {
  const list = el('dl', '');
  const add = (label, content, className = '') => {
    list.append(el('div', className, el('dt', '', label), el('dd', '', ...content)));
  };
  const { signals, news } = card;
  const sell = card.side === 'sell';
  // 순매도 카드의 signals.flow는 항상 참이라 실제 목록으로 확인한다.
  const inBothTop30 = ['foreign', 'institution'].every(investor =>
    dashboardData.markets[currentMarket][`${investor}_net_${card.side}`].some(row => row.code === card.code));
  const share = turnoverShare(card.foreign_eok + card.institution_eok, card.turnover_eok);
  const flowNote = [share && `거래대금의 ${share}`, inBothTop30 ? '동시 상위 30' : '', streakText(card, sell ? '순매도' : '순매수')].filter(Boolean).join(' · ');
  add('수급', [
    '외국인 ', signed(card.foreign_eok, 1), ' · 기관 ', signed(card.institution_eok, 1),
    ...(Number.isFinite(card.pension_eok)
      ? [' ', el('span', 'nowrap', '(연기금 ', signed(card.pension_eok, 1), ')억원')] : ['억원']),
    ...(flowNote ? [el('small', 'streak', flowNote)] : []),
    ...(card.flow_confirmed ? [] : [el('small', '', '장중 추정')]),
  ]);
  add('거래량', [
    Number.isFinite(card.volume_ratio) ? `5일 평균의 ${volumeRatio(card.volume_ratio)}` : '비교 불가',
    ...(Number.isFinite(card.change_pct) ? [' · 주가 ', signed(card.change_pct, 2), '%'] : []),
    ...(card.volume_date && card.volume_date !== volumeDate ? [el('small', '', `${card.volume_date.slice(5)} 마감`)] : []),
    ...breakoutNotes(card.code),
  ]);
  add('리포트', reportContent(card.report));
  add('뉴스', [
    ...newsContent(news),
    ...(Number.isFinite(card.news_count) ? [el('small', '', `네이버 언급 ${card.news_count}건${card.news_capped ? ' 이상' : ''}`)] : []),
  ]);
  if (news?.caution) {
    add('주의 기사', [articleLink(news.caution), ...(news.caution_count > 1 ? [` 외 ${news.caution_count - 1}건`] : [])], 'caution');
  }
  const count = Object.values(signals).filter(v => v === true).length;
  return el('article', 'highlight-card', el('h4', '', stockLink(card), el('span', 'signal-count', sell ? '순매도 · 거래량 급등' : `신호 ${count}/4`)), list);
}

function renderHighlights() {
  const section = document.getElementById('highlights');
  const data = dashboardData.highlights?.[currentMarket];
  section.hidden = !data?.cards.length && !data?.sell_cards?.length;
  if (section.hidden) return;
  const shown = (total, cards) => total > cards.length ? `(상위 ${cards.length}개 표시)` : '';
  const sellCards = data.sell_cards || [];
  document.getElementById('highlights-summary').textContent = [
    `수급 거래일 ${dashboardData.flow_trade_date || '미확인'}`,
    `동시 순매수 ${data.pool}종목 중 조건 충족 ${data.qualified}종목${shown(data.qualified, data.cards)}`,
    `동시 순매도 ${data.sell_pool ?? 0}종목 중 조건 충족 ${data.sell_qualified ?? 0}종목${shown(data.sell_qualified ?? 0, sellCards)}`,
  ].join(' · ');
  for (const [id, cards] of [['highlight-buy', data.cards], ['highlight-sell', sellCards]]) {
    const group = document.getElementById(id);
    group.hidden = !cards.length;
    group.querySelector('.card-grid').replaceChildren(...cards.map(highlightCard));
  }
  setHighlightsExpanded(false);
}

function setHighlightsExpanded(expanded) {
  const more = document.getElementById('highlights-more');
  const rest = document.querySelectorAll('.highlight-card:nth-child(n+4)').length;
  document.getElementById('highlights').classList.toggle('expanded', expanded);
  more.hidden = rest <= 0;
  more.setAttribute('aria-expanded', String(expanded));
  more.textContent = expanded ? '접기' : `${rest}개 더 보기`;
}

function render() {
  if (!dashboardData?.markets?.[currentMarket]) return;
  const joint = currentInvestor === 'joint';
  const sell = currentSide === 'sell';
  const direction = sell ? '순매도' : '순매수';
  const groups = dashboardData.markets[currentMarket];
  const rows = joint ? jointRows(groups, currentSide) : groups[`${currentInvestor}_net_${currentSide}`] || [];
  document.getElementById('scope').hidden = false;
  document.getElementById('scope').textContent = `${currentMarket === 'KOSPI' ? '코스피' : '코스닥'} · ` + (joint
    ? `동시 ${direction} ${rows.length}종목`
    : `${currentInvestor === 'foreign' ? '외국인' : '기관'} ${direction} ${rows.length}종목`);
  const note = document.getElementById('scope-note');
  const excluded = dashboardData.flow_excluded?.[currentMarket]?.[`${currentInvestor}_net_${currentSide}`];
  const compared = dashboardData.top30_compared_date;
  note.textContent = joint
    ? `외국인 또는 기관 ${direction} 상위 30개 목록에 포함된 종목 중, 두 투자자 금액이 모두 ${direction} 방향인 종목만 보여 주므로 30종목보다 적을 수 있습니다. 순위는 두 금액 중 작은 쪽의 절댓값 순입니다. 2거래일 이상 이어진 종목에는 연속 일수를 표시합니다.`
    : `장중 가집계 상위 30개 후보를 일별 집계 금액순으로 정렬했습니다.${excluded ? ` 일별 집계에서 ${direction}가 아닌 ${excluded}종목은 뺐습니다.` : ''}${compared ? ` 신규 ${rows.filter(row => row.is_new).length}종목은 ${compared} 목록에 없던 종목입니다.` : ''}`;
  note.hidden = !joint && !rows.some(row => row.flow_confirmed) && !excluded && !compared;
  updateJointCount(groups);
  document.getElementById('flow-group').colSpan = joint ? 2 : 1;
  document.getElementById('amount-label').textContent = joint || currentInvestor === 'foreign' ? '외국인' : '기관 (연기금)';
  document.getElementById('institution-label').hidden = !joint;
  if (rows.some(row => !Number.isFinite(row.net_amount_eok))) {
    chart?.destroy();
    document.querySelector('#table tbody').innerHTML = `<tr><td colspan="${joint ? 8 : 7}">거래금액 기준 데이터 갱신 대기 중</td></tr>`;
    return;
  }
  updateChart = () => renderChart(rows, joint);
  if (chartPanel.open) updateChart();
  renderTable(rows, joint);
  if (!rows.length) {
    document.querySelector('#table tbody').innerHTML = `<tr><td colspan="${joint ? 8 : 7}">${joint ? `외국인·기관 상위 30개 목록 기준으로 동시 ${direction} 종목이 없습니다.` : '선택한 시장의 목록에 해당 종목이 없습니다.'}</td></tr>`;
  }
}

function renderChart(rows, joint) {
  const ctx = document.getElementById('chart').getContext('2d');
  const top = rows.slice(0, 10);
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: top.map(r => r.name),
      datasets: joint ? [
        { label: '외국인(억원)', data: top.map(r => r.foreign_eok), backgroundColor: '#4f8cff' },
        { label: '기관(억원)', data: top.map(r => r.institution_eok), backgroundColor: '#36bea1' },
      ] : [{
        label: '순거래대금(억원)',
        data: top.map(r => r.net_amount_eok),
        backgroundColor: '#4f8cff',
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      plugins: { legend: { display: joint } },
      scales: {
        x: { title: { display: true, text: '순거래대금(억원)' }, ticks: { color: '#8a93a3' }, grid: { color: '#2a3240' } },
        y: { ticks: { color: '#e6e9ef' }, grid: { display: false } },
      },
    },
  });
}

function newsCell(count, trend, max, capped) {
  if (count == null || !trend?.length) return '조회 불가';
  const bars = trend.map(v => {
    const pct = Math.round((v / max) * 100);
    return `<span class="spark-bar" style="height:${pct}%" title="${v}건"></span>`;
  }).join('');
  const total = trend.reduce((sum, daily) => sum + daily, 0);
  const label = capped ? `<span title="API 조회 상한에 도달해 실제 건수는 더 많을 수 있습니다">${total}건 이상</span>` : `${total}건`;
  return `${label}<br><span class="sparkline" role="img" aria-label="최근 7일: ${trend.join(', ')}건${capped ? ' 이상' : ''}">${bars}</span>`;
}

function volumeRatio(value) {
  if (!Number.isFinite(value)) return '비교 불가';
  const marker = value >= 2 ? '▲ 급등 ' : value <= 0.67 ? '▼ ' : '';
  return `${marker}${value.toFixed(2)}배`;
}

function renderTable(rows, joint) {
  const tbody = document.querySelector('#table tbody');
  tbody.innerHTML = '';
  rows.forEach((r, i) => {
    const tr = document.createElement('tr');
    const amountClass = r.net_amount_eok >= 0 ? 'positive' : 'negative';
    const volume = dashboardData.volumes?.[r.code];
    const last = volume?.days?.at(-1);
    const streak = joint ? streakText(r, currentSide === 'sell' ? '순매도' : '순매수') : '';
    const max = Math.max(1, ...(r.news_trend || []), ...(r.google_news_trend || []));
    tr.innerHTML = `
      <td>${i + 1}</td>
      <td>${!joint && r.is_new ? '<span class="new-tag">신규</span>' : ''}${streak ? `<small class="streak">${streak}</small>` : ''}${r.flow_confirmed ? '' : '<small>수급 장중 추정</small>'}</td>
      ${(joint ? [r.foreign_eok, r.institution_eok] : [r.net_amount_eok]).map(v => `<td class="${amountClass}">${v.toLocaleString('ko-KR', {minimumFractionDigits: 2, maximumFractionDigits: 2})}${turnoverShare(v, r.turnover_eok) && `<small>${turnoverShare(v, r.turnover_eok)}</small>`}</td>`).join('')}
      <td>${volumeRatio(volume?.daily)}${last && last !== volumeDate ? `<small>${last} 마감</small>` : ''}</td>
      <td>${volumeRatio(volume?.weekly)}</td>
      <td>${newsCell(r.news_count, r.news_trend, max, r.news_capped)}</td>
      <td>${newsCell(r.google_news_count, r.google_news_trend, max, r.google_news_capped)}</td>
    `;
    tr.children[1].prepend(stockLink(r));
    tr.children[1].append(...breakoutNotes(r.code));
    if (currentInvestor !== 'foreign' && Number.isFinite(r.pension_eok)) {
      tr.children[joint ? 3 : 2].append(el('small', '', '(연기금 ', signed(r.pension_eok, 2), ')'));
    }
    tbody.appendChild(tr);
  });
}

const SIGNAL_NAMES = {
  card_buy: '체크할 종목 (순매수)', joint_buy: '동시 순매수', pivot_up: '전고점 돌파', day60_up: '60일 신고가',
  week52_up: '52주 신고가', surge: '거래량 급등', card_sell: '체크할 종목 (순매도)', joint_sell: '동시 순매도',
  pivot_down: '전저점 붕괴', day60_down: '60일 신저가', week52_down: '52주 신저가',
};

function statCells(stat) {
  if (!stat) return [el('td', 'pending', '집계 전'), el('td', 'pending', '-'), el('td', 'pending', '-')];
  const count = el('td', '', `${stat.count}건`);
  if (stat.count < 30) count.append(el('small', '', '표본 적음'));
  if (stat.excluded) count.append(el('small', '', `제외 ${stat.excluded}건`));
  return [count, el('td', '', signed(stat.return, 2), '%'),
    el('td', '', signed(stat.excess, 2), '%p', el('small', '', `지수보다 높음 ${stat.beat_pct}%`))];
}

function renderSignalStats() {
  const stats = dashboardData.signal_stats;
  document.getElementById('signal-stats').hidden = !stats;
  if (!stats) return;
  document.getElementById('signal-stats-note').textContent =
    `${stats.since}부터 ${stats.days}거래일 기록. 신호 다음 거래일 시가에 사서 5·20거래일째 종가에 판 것으로 계산하며, 그 기간이 지나야 결과가 나옵니다.`;
  document.querySelector('#signal-stats tbody').replaceChildren(...stats.rows.map(row =>
    el('tr', '', el('td', '', SIGNAL_NAMES[row.kind]), el('td', '', `${row.recorded}건`), ...statCells(row.d5), ...statCells(row.d20))));
}

function bindSegmented(id, key, apply) {
  document.getElementById(id).addEventListener('click', e => {
    const btn = e.target.closest(`[data-${key}]`);
    if (!btn) return;
    apply(btn.dataset[key]);
    for (const item of document.querySelectorAll(`#${id} button`)) {
      item.classList.toggle('active', item === btn);
      item.setAttribute('aria-pressed', String(item === btn));
    }
    render();
  });
}

let updateChart;
chartPanel.addEventListener('toggle', () => { if (chartPanel.open) updateChart?.(); });
document.getElementById('highlights-more').addEventListener('click', e => {
  setHighlightsExpanded(e.currentTarget.getAttribute('aria-expanded') !== 'true');
});
bindSegmented('markets', 'market', value => { currentMarket = value; if (dashboardData?.markets) renderHighlights(); });
bindSegmented('investors', 'investor', value => { currentInvestor = value; });
bindSegmented('sides', 'side', value => { currentSide = value; });
loadData().catch(() => { document.getElementById('generated-at').textContent = '시장별 데이터를 불러오지 못했습니다. 잠시 후 새로고침해 주세요.'; });

