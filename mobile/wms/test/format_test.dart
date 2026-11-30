import 'package:flutter_test/flutter_test.dart';
import 'package:wms/format.dart';

void main() {
  test('quantities are whole when whole, with three decimals when not', () {
    expect(quantityText(40), '40');
    expect(quantityText(2.5), '2.500');
  });

  test('the progress is what VENDER sent minus what is still to place; surpluses do not fill it', () {
    expect(placedShare(896, 267), closeTo(0.702, 0.001));
    expect(placedShare(400, 0), 1);
    expect(placedShare(0, 0), 0);
  });
}
