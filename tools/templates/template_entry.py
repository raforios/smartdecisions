'''
    The command line every template builder shares: where to write the
    template, and what was written.
'''
import argparse
from collections.abc import Callable
from pathlib import Path


def template_main(
    description: str,
    default_out: Path,
    build: Callable[[Path], list[str]]
) -> int:
    '''
        Reads `--out`, builds the template there and reports its headers and size.

        Args:
            description (str): What the builder makes, shown by `--help`.
            default_out (Path): Where the template goes when `--out` is not given.
            build (Callable[[Path], list[str]]): Writes the template and returns
                its headers.

        Returns:
            int: 0 on success.
    '''
    parser = argparse.ArgumentParser(description = description)
    parser.add_argument('--out', type = Path, default = default_out, help = 'Dónde escribirla.')
    args = parser.parse_args()
    headers = build(args.out)
    print(f'{len(headers)} columnas ({", ".join(headers)}) · '
          f'{args.out.stat().st_size:,} bytes → {args.out}')
    return 0
