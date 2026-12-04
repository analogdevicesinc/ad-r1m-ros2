#!/usr/bin/env python3
r"""
Convert a Gazebo Classic world (.world/.sdf) or model.sdf so it loads properly in Harmonic.

Example commands:
  port_classic_world.py old.world -o new.sdf --add-systems
  port_classic_world.py factory.world -o factory.sdf --add-systems --static-props \\
      --models-dir /ros_data/assets/models
  port_classic_world.py office.world -o office.sdf --media-dir ./media --media-as office_media

--models-dir folders are only read (to find model://<name>/materials/scripts/*.material).
See ad_r1m_gazebo/classic.py for the list of changes.
"""

import argparse
import sys

from ad_r1m_gazebo import classic


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('input', help='Classic .world or .sdf file')
    parser.add_argument('-o', '--output', help='output file (default: convert in place)')
    parser.add_argument('--models-dir', action='append', default=[],
                        help='folder with the models the file references (repeatable)')
    parser.add_argument('--media-dir', help='folder that file://media/ URIs point to')
    parser.add_argument('--media-as', help='rewrite file://media/... to model://<MEDIA_AS>/...')
    parser.add_argument('--add-systems', action='store_true',
                        help='add the Harmonic systems the robot needs (physics, sensors, ...)')
    parser.add_argument('--static-props', action='store_true',
                        help='make all dynamic models static (faster physics; props stop moving)')
    args = parser.parse_args()

    resolver = classic.UriResolver(args.models_dir, args.media_dir, args.media_as)
    report = classic.convert_file(args.input, args.output, resolver, add_systems=args.add_systems,
                                  static_props=args.static_props)
    print(f'{args.output or args.input}:')
    print(report.summary())
    return 0


if __name__ == '__main__':
    sys.exit(main())
