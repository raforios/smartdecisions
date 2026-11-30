/// A quantity as the warehouse reads it: whole when it is whole, with up to
/// three decimals when it is not.
String quantityText(num value) =>
    value == value.roundToDouble() ? value.toInt().toString() : value.toStringAsFixed(3);

/// How much of what VENDER sent is already accounted for, from 0 to 1:
/// what is still to place is the rest. What was found beyond the load is a
/// difference and never fills what is missing elsewhere.
double placedShare(num expected, num toPlace) =>
    expected <= 0 ? 0 : ((expected - toPlace) / expected).clamp(0.0, 1.0).toDouble();
