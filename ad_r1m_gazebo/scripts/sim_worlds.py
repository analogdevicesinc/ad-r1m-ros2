#!/usr/bin/env python3
"""
Manage the worlds of the AD-R1M simulation.

  list                      registered worlds and whether they are ready to run
  check <world>             warnings for a world (missing systems/models, Classic materials)
  fetch <world>|all         download what a world needs: Fuel models into the gz cache, and the
                            Classic model sets (converted for Harmonic) into <data>/assets/
  import <file|fuel-url>    add a world: copied to <data>/worlds/<name>/, converted if it is a
                            Classic world, registered in <data>/worlds.yaml
  remove <name>             unregister an imported world and delete its folder
  paths                     print the GZ_SIM_RESOURCE_PATH used by the simulation

<data> is --data-dir, default $SIM_DATA_DIR or /ros_data (the sim's ros_data folder in Docker).
In Docker, run these through `./sim.sh worlds ...`.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

from ad_r1m_gazebo import classic, worlds
import yaml

USER_REGISTRY_HEADER = """\
# User world registry, merged on top of ad_r1m_gazebo/config/worlds.yaml.
# Written by `sim_worlds.py import`; you can also edit it by hand (same keys as the package file).
"""


# -- helpers --------------------------------------------------------------------------------------

def data_dir(args):
    path = args.data_dir or os.environ.get('SIM_DATA_DIR') or '/ros_data'
    return os.path.abspath(os.path.expanduser(path))


def assets_dir(data):
    return os.path.join(data, 'assets')


def load_classic_sets():
    with open(os.path.join(worlds.share_dir(), 'config', 'classic_assets.yaml')) as f:
        return (yaml.safe_load(f) or {}).get('sets', {})


_GZ_CLI = []


def gz_cli():
    """
    Return 'gz' (Harmonic) or 'ign' (Fortress), or None.

    A host with Gazebo Classic also has a `gz` binary, without the `fuel`/`sdf` subcommands, so
    the command is probed rather than just found.
    """
    if not _GZ_CLI:
        _GZ_CLI.append(None)
        for exe in ('gz', 'ign'):
            if shutil.which(exe) and subprocess.run(
                    [exe, 'fuel', 'download', '--help'], stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL).returncode == 0:
                _GZ_CLI[0] = exe
                break
    return _GZ_CLI[0]


def fuel_cache_dir():
    return os.environ.get('GZ_FUEL_CACHE_PATH',
                          os.path.join(os.path.expanduser('~'), '.gz', 'fuel'))


def fuel_cached(url):
    # https://fuel.gazebosim.org/1.0/<owner>/<models|worlds>/<name> -> cache/<host>/<owner>/...
    parts = url.rstrip('/').split('/')
    if len(parts) < 4:
        return False
    host, owner, kind, name = parts[2], parts[-3], parts[-2], parts[-1]
    folder = os.path.join(fuel_cache_dir(), host, owner.lower(), kind.lower(),
                          name.lower().replace(' ', '%20'))
    return os.path.isdir(folder) or os.path.isdir(folder.replace('%20', ' '))


def fuel_download(url):
    exe = gz_cli()
    if exe is None:
        raise RuntimeError('no Gazebo command line with `fuel` support (gz sim / ign gazebo)')
    print(f'  downloading {url}')
    subprocess.run([exe, 'fuel', 'download', '-u', url, '-v', '2'], check=True)


def missing_asset_models(entry, data):
    sets = load_classic_sets()
    missing = []
    for set_name in entry.get('assets') or []:
        spec = sets.get(set_name, {})
        for model in spec.get('models', []):
            if not os.path.isdir(os.path.join(assets_dir(data), 'models', model)):
                missing.append(model)
        media = spec.get('media')
        if media and not os.path.isdir(os.path.join(assets_dir(data), 'models', media['as'])):
            missing.append(media['as'])
    return missing


def read_user_registry(data):
    path = os.path.join(data, 'worlds.yaml')
    try:
        with open(path) as f:
            content = yaml.safe_load(f) or {}
    except FileNotFoundError:
        content = {}
    content.setdefault('worlds', {})
    if content['worlds'] is None:
        content['worlds'] = {}
    return path, content


def write_user_registry(path, content):
    with open(path, 'w') as f:
        f.write(USER_REGISTRY_HEADER)
        yaml.safe_dump(content, f, sort_keys=False, default_flow_style=None)


def validate_sdf(path, data):
    exe = gz_cli()
    if exe is None:
        return
    # Same model search path as the simulation, so model:// includes resolve
    paths = os.pathsep.join(worlds.resource_paths(data))
    env = dict(os.environ, SDF_PATH=paths, GZ_SIM_RESOURCE_PATH=paths,
               IGN_GAZEBO_RESOURCE_PATH=paths)
    result = subprocess.run([exe, 'sdf', '-k', path], capture_output=True, text=True, env=env)
    text = (result.stdout + result.stderr).strip()
    print(f'  gz sdf -k: {text.splitlines()[-1] if text else "ok"}')


# -- git download of the Classic model sets -------------------------------------------------------

def git(*args, cwd=None):
    subprocess.run(['git', *args], cwd=cwd, check=True)


def sparse_checkout(repo, commit, folders, dest):
    """Shallow, sparse, blob-filtered checkout: downloads only `folders` at `commit`."""
    if not os.path.isdir(os.path.join(dest, '.git')):
        os.makedirs(dest, exist_ok=True)
        git('init', '-q', cwd=dest)
        git('remote', 'add', 'origin', repo, cwd=dest)
    git('sparse-checkout', 'init', '--cone', cwd=dest)
    git('sparse-checkout', 'set', *folders, cwd=dest)
    try:
        git('fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', commit, cwd=dest)
    except subprocess.CalledProcessError:
        # Some servers refuse fetching a commit by id: fall back to the default branch
        print(f'  fetching {commit[:10]} failed, using the default branch instead')
        git('fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', cwd=dest)
    git('-c', 'advice.detachedHead=false', 'checkout', '-q', '--detach', 'FETCH_HEAD', cwd=dest)


def fetch_classic_set(set_name, spec, data):
    print(f'[{set_name}] {spec["repo"]} @ {spec["commit"][:10]}  ({spec.get("license", "")})')
    subdir = spec.get('subdir', '.').strip('/')
    prefix = '' if subdir in ('', '.') else subdir + '/'
    folders = [prefix + m for m in spec['models']]
    media = spec.get('media')
    if media:
        folders.append(media['from'])

    checkout = os.path.join(assets_dir(data), '.cache', set_name)
    sparse_checkout(spec['repo'], spec['commit'], folders, checkout)

    models_out = os.path.join(assets_dir(data), 'models')
    os.makedirs(models_out, exist_ok=True)
    copied = []
    for model in spec['models']:
        src = os.path.join(checkout, prefix + model)
        if not os.path.isdir(src):
            print(f'  warning: {model} not found in {set_name}')
            continue
        shutil.copytree(src, os.path.join(models_out, model), dirs_exist_ok=True)
        copied.append(model)
    media_as = None
    if media:
        media_as = media['as']
        shutil.copytree(os.path.join(checkout, media['from']),
                        os.path.join(models_out, media_as), dirs_exist_ok=True)
        classic.fix_mesh_texture_paths(os.path.join(models_out, media_as))

    # Keep the upstream licence with the copies
    licenses = os.path.join(assets_dir(data), 'licenses')
    os.makedirs(licenses, exist_ok=True)
    for name in ('LICENSE', 'COPYING', 'NOTICE'):
        if os.path.isfile(os.path.join(checkout, name)):
            shutil.copy(os.path.join(checkout, name), os.path.join(licenses, f'{set_name}-{name}'))

    resolver = classic.UriResolver([models_out], os.path.join(models_out, media_as)
                                   if media_as else None, media_as)
    converted = 0
    for model in copied:
        converted += len(classic.convert_model_dir(os.path.join(models_out, model), resolver))
    print(f'  {len(copied)} models copied to {models_out}, {converted} model files converted')
    return spec


def write_sources(data):
    """List every model set present in <data>/assets, with source, commit and licence."""
    path = os.path.join(assets_dir(data), 'SOURCES.md')
    lines = ['# Downloaded third-party assets (not part of the AD-R1M repository)', '',
             'Upstream licence files are in licenses/.', '']
    sets = load_classic_sets()
    models_out = os.path.join(assets_dir(data), 'models')
    present = [name for name, spec in sets.items()
               if any(os.path.isdir(os.path.join(models_out, m)) for m in spec['models'])]
    for set_name in sorted(present):
        spec = sets[set_name]
        lines += [f'## {set_name}', f'- Source: {spec["repo"]} (commit {spec["commit"]})',
                  f'- License: {spec.get("license", "see the source repository")}',
                  '- Converted for Gazebo Harmonic by ad_r1m_gazebo/scripts/port_classic_world.py '
                  '(material scripts replaced by colours / PBR textures)',
                  f'- Models: {", ".join(spec["models"])}', '']
    with open(path, 'w') as f:
        f.write('\n'.join(lines))


# -- commands -------------------------------------------------------------------------------------

def cmd_list(args):
    data = data_dir(args)
    registry = worlds.registry(data)
    paths = worlds.resource_paths(data)
    print(f'{"world":16} {"source":8} {"status":32} spawn (x, y, z, Y)')
    for name in sorted(registry):
        entry = registry[name]
        source = 'user' if entry['_base'].startswith(data) else 'package'
        try:
            world = worlds.resolve_world(name, data)
        except ValueError as e:
            print(f'{name:16} {source:8} error: {e}')
            continue
        status = 'ready'
        if world.is_file and not os.path.isfile(world.uri):
            status = 'file missing'
        elif missing_asset_models(entry, data):
            status = f'needs: sim_worlds.py fetch {name}'
        elif any(not fuel_cached(u) for u in entry.get('fuel') or []):
            status = 'ready (Fuel download on first run)'
        elif worlds.check_world(world, paths):
            status = f'warnings: sim_worlds.py check {name}'
        s = world.spawn
        print(f'{name:16} {source:8} {status:32} {s["x"]:g}, {s["y"]:g}, {s["z"]:g}, {s["Y"]:g}')
    return 0


def cmd_check(args):
    data = data_dir(args)
    world = worlds.resolve_world(args.world, data)
    print(f'{world.name}: {world.uri}')
    warnings = worlds.check_world(world, worlds.resource_paths(data))
    for w in warnings:
        print(f'  warning: {w}')
    missing = missing_asset_models(world.entry, data)
    if missing:
        print(f'  missing assets ({len(missing)}): run `sim_worlds.py fetch {world.name}`')
    if not warnings and not missing:
        print('  no problems found')
    return 1 if warnings or missing else 0


def cmd_fetch(args):
    data = data_dir(args)
    registry = worlds.registry(data)
    names = sorted(registry) if args.world == 'all' else [args.world]
    sets = load_classic_sets()
    fetched, failed = set(), []
    for name in names:
        if name not in registry:
            raise SystemExit(f"Unknown world '{name}'. Registered: {', '.join(sorted(registry))}")
        entry = registry[name]
        print(f'== {name}')
        try:
            for url in entry.get('fuel') or []:
                fuel_download(url)
            for set_name in entry.get('assets') or []:
                if set_name not in fetched:
                    fetch_classic_set(set_name, sets[set_name], data)
                    fetched.add(set_name)
        except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
            print(f'  failed: {e}')
            failed.append(name)
            continue
        if not entry.get('fuel') and not entry.get('assets'):
            print('  nothing to download')
    if fetched:
        write_sources(data)
        print(f'Licences and sources: {os.path.join(assets_dir(data), "SOURCES.md")}')
    if failed:
        print(f'Failed: {", ".join(failed)} (see the messages above)', file=sys.stderr)
        return 1
    return 0


def _find_fuel_world_file(url):
    name = url.rstrip('/').split('/')[-1].lower()
    owner = url.rstrip('/').split('/')[-3].lower()
    pattern = os.path.join(fuel_cache_dir(), '*', owner, 'worlds', name.replace(' ', '%20'), '*')
    versions = sorted(glob.glob(pattern), key=lambda p: int(os.path.basename(p))
                      if os.path.basename(p).isdigit() else -1)
    for version in reversed(versions):
        files = (glob.glob(os.path.join(version, '*.sdf'))
                 + glob.glob(os.path.join(version, '*.world')))
        if files:
            return files[0]
    return None


def _parse_spawn(text):
    if not text:
        return {'x': 0.0, 'y': 0.0, 'z': 0.0, 'Y': 0.0}
    values = [float(v) for v in text.split(',')]
    keys = ['x', 'y', 'z', 'Y']
    return {k: v for k, v in zip(keys, values + [0.0] * (4 - len(values)))}


def cmd_import(args):
    data = data_dir(args)
    source = args.source
    registry_path, registry = read_user_registry(data)
    spawn = _parse_spawn(args.spawn)

    if source.startswith(('http://', 'https://')):
        if '/worlds/' not in source:
            raise SystemExit('Only Fuel *world* URLs can be imported (.../<owner>/worlds/<name>). '
                             'For a Fuel model, include it in a world file with <include><uri>.')
        name = args.name or source.rstrip('/').split('/')[-1].lower().replace(' ', '_')
        fuel_download(source)
        world_file = _find_fuel_world_file(source)
        entry = {'url': source, 'spawn': spawn}
        if world_file:
            plugins = ET.parse(world_file).getroot().iter('plugin')
            filenames = {p.get('filename', '') for p in plugins}
            lacks = [f for f in worlds.SENSOR_SYSTEMS if not any(f in p for p in filenames)]
            if filenames and lacks:
                # Has its own systems but not the ones the robot's sensors need: use a local copy
                dest = os.path.join(data, 'worlds', name, f'{name}.sdf')
                report = classic.convert_file(world_file, dest, add_systems=True)
                print(report.summary())
                entry = {'file': f'{name}/{name}.sdf', 'spawn': spawn, 'fuel': [source]}
    else:
        src = os.path.abspath(os.path.expanduser(source))
        if not os.path.isfile(src):
            raise SystemExit(f'{src} does not exist')
        name = args.name or os.path.splitext(os.path.basename(src))[0]
        world_dir = os.path.join(data, 'worlds', name)
        if os.path.exists(world_dir) and not args.force:
            raise SystemExit(f'{world_dir} already exists (use --force to overwrite)')
        os.makedirs(world_dir, exist_ok=True)

        models_out = os.path.join(data, 'models')
        for models in args.models or []:
            models = os.path.abspath(os.path.expanduser(models))
            for model in sorted(os.listdir(models)):
                if os.path.isdir(os.path.join(models, model)):
                    shutil.copytree(os.path.join(models, model), os.path.join(models_out, model),
                                    dirs_exist_ok=True)
            print(f'  models copied from {models} to {models_out}')

        media_src = os.path.join(os.path.dirname(src), 'media')
        media_as = None
        if os.path.isdir(media_src):
            media_as = f'{name}_media'
            shutil.copytree(media_src, os.path.join(models_out, media_as), dirs_exist_ok=True)
            classic.fix_mesh_texture_paths(os.path.join(models_out, media_as))
            print(f'  media/ copied as model://{media_as}/')
        resolver = classic.UriResolver(
            [models_out, os.path.join(assets_dir(data), 'models'),
             os.path.join(worlds.share_dir(), 'models')],
            os.path.join(models_out, media_as) if media_as else None, media_as)

        dest = os.path.join(world_dir, f'{name}.sdf')
        if args.no_convert:
            shutil.copy(src, dest)
        else:
            report = classic.convert_file(src, dest, resolver, add_systems=True,
                                          static_props=args.static_props,
                                          header=f'Imported from {os.path.basename(src)} by '
                                                 'sim_worlds.py')
            print(report.summary())
            for model in sorted(os.listdir(models_out)) if os.path.isdir(models_out) else []:
                classic.convert_model_dir(os.path.join(models_out, model), resolver)
        validate_sdf(dest, data)
        entry = {'file': f'{name}/{name}.sdf', 'spawn': spawn}

    registry['worlds'][name] = entry
    write_user_registry(registry_path, registry)
    print(f"Registered '{name}' in {registry_path}")
    print(f'Run it:  ./sim.sh up sim --world {name}   (sim_bringup.launch.py world:={name})')
    return 0


def cmd_remove(args):
    data = data_dir(args)
    registry_path, registry = read_user_registry(data)
    if args.name not in registry['worlds']:
        raise SystemExit(f"'{args.name}' is not in {registry_path} "
                         "(package worlds can't be removed)")
    del registry['worlds'][args.name]
    write_user_registry(registry_path, registry)
    world_dir = os.path.join(data, 'worlds', args.name)
    if os.path.isdir(world_dir):
        shutil.rmtree(world_dir)
    print(f"Removed '{args.name}'")
    return 0


def cmd_paths(args):
    print(os.pathsep.join(worlds.resource_paths(data_dir(args))))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data-dir', help='sim data folder (default: $SIM_DATA_DIR or /ros_data)')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list').set_defaults(func=cmd_list)
    p = sub.add_parser('check')
    p.add_argument('world')
    p.set_defaults(func=cmd_check)
    p = sub.add_parser('fetch')
    p.add_argument('world', help='world name, or "all"')
    p.set_defaults(func=cmd_fetch)
    p = sub.add_parser('import')
    p.add_argument('source', help='world file (.world/.sdf) or Fuel world URL')
    p.add_argument('--name', help='registry name (default: file name)')
    p.add_argument('--models', action='append',
                   help='folder of models the world uses (repeatable)')
    p.add_argument('--spawn', help='robot spawn pose "x,y,z,yaw" (default 0,0,0,0)')
    p.add_argument('--no-convert', action='store_true', help='copy the file as is')
    p.add_argument('--static-props', action='store_true',
                   help='make all dynamic models static (use if the world runs slowly)')
    p.add_argument('--force', action='store_true', help='overwrite an existing imported world')
    p.set_defaults(func=cmd_import)
    p = sub.add_parser('remove')
    p.add_argument('name')
    p.set_defaults(func=cmd_remove)
    sub.add_parser('paths').set_defaults(func=cmd_paths)
    args = parser.parse_args()
    try:
        return args.func(args)
    except (ValueError, RuntimeError, subprocess.CalledProcessError) as e:
        print(f'error: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
