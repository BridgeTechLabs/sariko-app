// QĐ-V4, same formula as backend apis/vouchers.py discount(): dishes only, never the delivery fee, and VNPay still
// gets at least its minimum. Whole VND; 0 = the voucher can't be used on this cart. The server decides; this only shows it.
export function voucherDiscount(valueVnd, subtotal, deliveryFee, vnpayMin) {
    return Math.max(0, Math.min(valueVnd, subtotal, subtotal + (deliveryFee || 0) - vnpayMin))
}
