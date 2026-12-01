import 'package:flutter_test/flutter_test.dart';
import 'package:wms/updates.dart';

void main() {
  const published = {'build': 3, 'version': '1.0.2', 'apk': 'https://wms-vender.com/app/vender/wms.apk'};

  test('a published release newer than the installed build is offered', () {
    final release = newerThan(published, 2);
    expect(release?.version, '1.0.2');
    expect(release?.apk, 'https://wms-vender.com/app/vender/wms.apk');
  });

  test('the same or an older release, or a file that is not a release, is not', () {
    expect(newerThan(published, 3), isNull);
    expect(newerThan({'build': '3', 'version': '1.0.2', 'apk': 'x'}, 1), isNull);
    expect(newerThan('<!doctype html>', 1), isNull);
  });
}
