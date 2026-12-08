// 20261207-voucher V9 (the 3 cases of screen C): node tests/frontend/voucherDiscount.check.mjs
import assert from 'node:assert/strict'
import { voucherDiscount } from '../../frontend/src/utils/voucherDiscount.js'

// full voucher: 180.000 dishes + 32.000 delivery -> 20.000 off
assert.equal(voucherDiscount(20000, 180000, 32000, 10000), 20000)
// dishes only: 15.000 dishes + 25.000 delivery -> 15.000 off, never the delivery fee
assert.equal(voucherDiscount(20000, 15000, 25000, 10000), 15000)
// VNPay minimum: 15.000 + 5.000 -> 10.000 off, VNPay still takes 10.000
assert.equal(voucherDiscount(20000, 15000, 5000, 10000), 10000)
// no quote yet (fee null) and a cart below the minimum: nothing off, never negative
assert.equal(voucherDiscount(20000, 15000, null, 10000), 5000)
assert.equal(voucherDiscount(20000, 8000, 0, 10000), 0)
console.log('voucherDiscount: all checks passed')
