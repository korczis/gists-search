// Static deployment defaults. tools/serve_ui.py replaces this at request time
// with local settings (Meilisearch URL + search-only key) when serving locally.
window.GISTS_CONFIG = {
  backend: 'static',
  dataUrl: 'data/docs.json',
  summaryUrl: 'data/summary.json',
  meiliUrl: null,
  meiliKey: null,
  meiliIndex: null,
  note: 'Metadata-only index: descriptions, titles, filenames and outlines. File contents are not published.',
};
