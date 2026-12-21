const runButton = document.querySelector('#run-report');
const failButton = document.querySelector('#simulate-failure');
const statusLine = document.querySelector('#report-status');
const errorPanel = document.querySelector('#report-error');
const results = document.querySelector('#report-results');
const rows = document.querySelector('#report-rows');
const runDetails = document.querySelector('#report-run');

function addStoreRow(store) {
  const row = rows.insertRow();
  const name = document.createElement('th');
  name.scope = 'row';
  name.textContent = store.store_name;
  row.append(name);
  row.insertCell().textContent = store.sold_units;
  row.insertCell().textContent = store.returned_units;
  row.insertCell().textContent = `${store.return_rate_pct.toFixed(2)}%`;
}

async function loadReport(simulateFailure = false) {
  runButton.disabled = true;
  failButton.disabled = true;
  statusLine.textContent = 'Loading the report…';
  errorPanel.hidden = true;
  results.hidden = true;
  runDetails.hidden = true;
  rows.replaceChildren();

  try {
    const path = simulateFailure ? '/api/return-rates?scenario=failed-load' : '/api/return-rates';
    const response = await fetch(path);
    const payload = await response.json();
    if (payload.run_id) {
      const code = document.createElement('code');
      code.textContent = payload.run_id;
      runDetails.replaceChildren('Run ID ', code);
      runDetails.hidden = false;
    }

    if (!response.ok) {
      statusLine.textContent = 'Report unavailable';
      const stage = payload.stage ? ` Stage: ${payload.stage}.` : '';
      errorPanel.textContent = `${payload.error}${stage} Check the server terminal, then select Run report to retry.`;
      errorPanel.hidden = false;
      return;
    }

    for (const store of payload.rows) addStoreRow(store);
    const count = payload.rows.length;
    statusLine.textContent = count === 0 ? 'No stores met both thresholds.' : `${count} ${count === 1 ? 'store' : 'stores'} met both thresholds.`;
    results.hidden = count === 0;
  } catch {
    statusLine.textContent = 'Report unavailable';
    errorPanel.textContent = 'Could not read the API response. Check that the local server is running, then select Run report.';
    errorPanel.hidden = false;
  } finally {
    runButton.disabled = false;
    failButton.disabled = false;
  }
}

runButton.addEventListener('click', () => loadReport());
failButton.addEventListener('click', () => loadReport(true));
loadReport();
