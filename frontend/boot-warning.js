/* ES modules are blocked on file://, so warn before the module entrypoint. */
if (location.protocol === 'file:') {
  const view = document.getElementById('view');
  if (view) {
    view.innerHTML = '<div class="alert is-warn"><b>The studio needs its local server.</b>'
      + '<p>In the project folder run <code>python3 run_frontend.py</code>, then open '
      + '<code>http://127.0.0.1:8000/frontend/</code>.</p></div>';
  }
}