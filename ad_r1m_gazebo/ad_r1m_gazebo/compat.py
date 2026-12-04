"""
Small helpers for the sim launch files: ROS distro differences, config lookup, namespaces.

Humble uses geometry_msgs/Twist for velocity commands. Jazzy's diff_drive_controller only
accepts TwistStamped on ~/cmd_vel, so every cmd_vel producer (teleop, Nav2, the HIL controller)
and twist_mux must publish stamped messages there.
"""

import os
import re
import tempfile

from ament_index_python.packages import get_package_share_directory
import yaml

ROS_DISTRO = os.environ.get('ROS_DISTRO', 'humble')

# Nodes that publish cmd_vel and read `enable_stamped_cmd_vel` (Jazzy and later)
NAV2_CMD_VEL_NODES = ('controller_server', 'behavior_server', 'velocity_smoother',
                      'collision_monitor', 'docking_server')
# Humble-style plugin names ("nav2_behaviors/Spin") became "nav2_behaviors::Spin"
NAV2_SLASH_PLUGIN = re.compile(r'^(nav2_\w+)/(\w+)$')
# bt_navigator's navigators are plugins from Jazzy on; it fills these in only when `navigators`
# is exactly its default list
NAV2_NAVIGATOR_PLUGINS = {
    'navigate_to_pose': 'nav2_bt_navigator::NavigateToPoseNavigator',
    'navigate_through_poses': 'nav2_bt_navigator::NavigateThroughPosesNavigator',
}


def uses_stamped_twist(distro=None):
    """Return True if cmd_vel is TwistStamped (same rule as drive_control.launch.py)."""
    return (distro or ROS_DISTRO) >= 'jazzy'


def slam_toolbox_is_lifecycle(distro=None):
    """Return True if slam_toolbox's nodes are lifecycle nodes (Jazzy and later)."""
    return (distro or ROS_DISTRO) >= 'jazzy'


def diff_drive_cmd_vel_topic(distro=None):
    if uses_stamped_twist(distro):
        return 'diff_drive_controller/cmd_vel'
    return 'diff_drive_controller/cmd_vel_unstamped'


def normalize_namespace(namespace):
    """'' or 'robot1' (the robot compose passes '/', which means no namespace)."""
    return (namespace or '').strip().strip('/')


def config_file(config_dir, name, default):
    """<config_dir>/<name> if it exists, otherwise the package default."""
    if config_dir:
        candidate = os.path.join(config_dir, name)
        if os.path.isfile(candidate):
            return candidate
    return default


def resolve_file(value, default):
    """
    Resolve a file argument.

    Empty means `default`; absolute paths are kept; '<package>/<path>' is resolved in that
    package's share folder.
    """
    value = (value or '').strip()
    if not value:
        return default
    value = os.path.expanduser(value)
    if os.path.isabs(value):
        return value
    package, _, rest = value.partition('/')
    if rest:
        try:
            return os.path.join(get_package_share_directory(package), rest)
        except LookupError:
            pass
    return os.path.abspath(value)


def adapt_nav2_params(params_file, distro=None):
    """
    Return a Nav2 params file that works on this distro.

    Humble: the file is returned unchanged. Jazzy and later: a temporary copy with
      - plugin names converted from "pkg/Class" to "pkg::Class",
      - `progress_checker_plugins` added next to the Humble `progress_checker_plugin`,
      - `enable_stamped_cmd_vel: true` on the nodes that publish cmd_vel,
      - `<navigator>.plugin` for bt_navigator's `navigators` that have none (Humble's
        built-in navigators are plugins on Jazzy).
    """
    if not uses_stamped_twist(distro):
        return params_file

    with open(params_file) as f:
        params = yaml.safe_load(f) or {}

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == 'plugin' and isinstance(value, str):
                    node[key] = NAV2_SLASH_PLUGIN.sub(r'\1::\2', value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(params)
    for node_name, section in params.items():
        ros_params = section.get('ros__parameters') if isinstance(section, dict) else None
        if not isinstance(ros_params, dict):
            continue
        checker = ros_params.get('progress_checker_plugin')
        if checker and 'progress_checker_plugins' not in ros_params:
            ros_params['progress_checker_plugins'] = [checker]
        if node_name in NAV2_CMD_VEL_NODES:
            ros_params['enable_stamped_cmd_vel'] = True
        if node_name == 'bt_navigator':
            for navigator in ros_params.get('navigators') or []:
                section = ros_params.setdefault(navigator, {})
                if (isinstance(section, dict) and 'plugin' not in section
                        and navigator in NAV2_NAVIGATOR_PLUGINS):
                    section['plugin'] = NAV2_NAVIGATOR_PLUGINS[navigator]

    out = tempfile.NamedTemporaryFile('w', prefix='nav2_params_', suffix='.yaml', delete=False)
    with out:
        yaml.safe_dump(params, out, sort_keys=False)
    return out.name
