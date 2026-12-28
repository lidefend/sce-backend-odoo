import assert from 'node:assert/strict';

const idOf = value => Array.isArray(value) ? value[0] : value;

function checkLine(line, expected) {
  assert.ok(Number.isSafeInteger(line.id) && line.id > 0);
  assert.ok(expected.date && expected.date !== 'False');
  const actual = {
    product: idOf(line.product_id), unit: idOf(line.product_uom),
    qty: line.product_qty, price: line.price_unit,
    subtotal: line.price_subtotal, date: line.date_planned,
  };
  assert.deepEqual(actual, expected);
  console.log('[purchase] readback', JSON.stringify({ id: line.id, ...actual }));
}

export async function readLine(response, draft, existing, savedId) {
  assert.ok(response.ok());
  const body = await response.json();
  assert.equal(body.ok, true);
  const records = body.data.records;
  assert.ok(Array.isArray(records));
  assert.equal(records.length, existing ? 2 : 1);
  const { native_form: expected, original } = draft.comparison;
  assert.equal(expected.product, draft.comparison.product);
  assert.equal(expected.unit, draft.comparison.unit);
  assert.deepEqual([expected.qty, expected.price, expected.subtotal], existing ? [5, 11, 55] : [3, 17, 51]);
  if (existing) {
    const retained = records.filter(row => row.id === original.id);
    assert.equal(retained.length, 1);
    assert.deepEqual([original.expected.qty, original.expected.price], [3, 17]);
    checkLine(retained[0], original.expected);
  }
  const added = records.filter(row => idOf(row.product_id) === expected.product);
  assert.equal(added.length, 1);
  if (existing) assert.notEqual(added[0].id, original.id);
  checkLine(added[0], expected);
  if (savedId !== undefined) assert.equal(added[0].id, savedId);
  return added[0].id;
}
