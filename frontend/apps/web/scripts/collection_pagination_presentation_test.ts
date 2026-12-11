import assert from 'node:assert/strict';
import {
  resolveCollectionPageOffset,
  resolveCollectionPaginationMode,
} from '../src/app/presentation/collectionPaginationPresentation';

assert.equal(resolveCollectionPaginationMode({ groupedWindow: true, paged: true }), 'grouped');
assert.equal(resolveCollectionPaginationMode({ groupedWindow: false, paged: true }), 'paged');
assert.equal(resolveCollectionPaginationMode({ groupedWindow: false, paged: false }), 'count');
assert.equal(resolveCollectionPageOffset({ requestedOffset: -40, total: 95, limit: 20 }), 0);
assert.equal(resolveCollectionPageOffset({ requestedOffset: 1000, total: 95, limit: 20 }), 80);
assert.equal(resolveCollectionPageOffset({ requestedOffset: 20, total: 95, limit: 20 }), 20);
console.log('[collection_pagination_presentation_test] PASS cases=6');
