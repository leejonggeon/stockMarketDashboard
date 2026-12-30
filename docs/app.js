let dashboardData = null;
let chart = null;
let currentPeriod = '1d';

async function loadData() {
  const res = await fetch('./data.json', { cache: 'no-store' });
  dashboardData = await res.json();
  document.getElementById('generated-at').textContent =
    `기준일: ${dashboardData.generated_at}`;
  render();
}

function render() {
  const rows = (dashboardData.periods[currentPeriod] || []);
  renderChart(rows);
  renderTable(rows);
}

function renderChart(rows) {
  const ctx = document.getElementById('chart').getContext('2d');
  const top = rows.slice(0, 10);
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: top.map(r => r.name),
      datasets: [{
        label: '관심도 점수',
        data: top.map(r => r.score),
        backgroundColor: '#4f8cff',
        borderRadius: 4,
      }],
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: '#8a93a3' }, grid: { color: '#2a3240' }, min: 0, max: 1 },
        y: { ticks: { color: '#e6e9ef' }, grid: { display: false } },
      },
    },
  });
}

function renderTable(rows) {
  const tbody = document.querySelector('#table tbody');
  tbody.innerHTML = '';
  rows.forEach((r, i) => {
    const tr = document.createElement('tr');
    const netBuyClass = r.net_buy >= 0 ? 'positive' : 'negative';
    tr.innerHTML = `
      <td>${i + 1}</td>
      <td>${r.name}</td>
      <td>${r.score.toFixed(3)}</td>
      <td>${r.news_count}</td>
      <td class="${netBuyClass}">${Math.round(r.net_buy).toLocaleString()}</td>
    `;
    tbody.appendChild(tr);
  });
}

document.getElementById('tabs').addEventListener('click', (e) => {
  const btn = e.target.closest('.tab');
  if (!btn) return;
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');
  currentPeriod = btn.dataset.period;
  render();
});

loadData();
