// These tests exercise the saved individual inspection even when a later batch is the default.
module.exports = async function useIndividualInspection(page, base) {
  const status = await (await page.request.get(new URL('/api/status', base).href)).json();
  const desk = await (await page.request.get(new URL('/api/desk', base).href)).json();
  if (status.batch) {
    await page.route('**/api/status', route => route.fulfill({json:{
      ...status, batch:false, inspection:desk.id, completed:desk.completed
    }}));
  }
  return desk;
};
