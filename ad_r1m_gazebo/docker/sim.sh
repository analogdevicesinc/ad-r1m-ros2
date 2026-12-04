#!/usr/bin/env bash
#
# AD-R1M simulation launcher: docker compose with presets, GPU/WSL detection and X11 access.
# Run `./sim.sh help`. Everything it does is plain docker compose (see compose.yaml); use
# `--dry-run` to see the exact command.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
# e.g. DOCKER="sudo -E docker" if your user is not in the docker group
read -r -a DOCKER <<< "${DOCKER:-docker}"
# Compose project (name: in compose.yaml): its containers carry it as a label
PROJECT="${COMPOSE_PROJECT_NAME:-$(sed -n 's/^name:[[:space:]]*//p' "$HERE/compose.yaml")}"

die() { echo "sim.sh: error: $*" >&2; exit 1; }
info() { echo "sim.sh: $*" >&2; }

usage() {
    cat <<'EOF'
Usage: ./sim.sh <command> [options]

Commands:
  up <preset> [options]   start a use case (foreground; Ctrl-C stops what this command started)
  add <layer> [options]   add localization, SLAM, Nav2 or HIL to the running simulation, without
                          restarting it (foreground; Ctrl-C stops only this layer)
  stop <layer>            stop one layer (e.g. one added with add -d); the simulation keeps running
  down                    stop and remove all simulation containers, layers included
  ps                      list the running simulation containers
  logs [service]          follow the output of all services, or of one
  shell                   bash inside the simulation (same ROS network, workspace sourced)
  teleop                  keyboard teleop in this terminal
  save-map [name]         save the current /map to ros_data/maps/saved/<name>.{yaml,pgm}
                          (shell, teleop, save-map join the running simulation: same distro,
                          RMW, dev mode, ...; with none running, --distro D picks the image)
  worlds <args>           list | check <world> | fetch <world>|all | paths
                          | import <file.sdf|.world|fuel-url> [--name N] [--models DIR] [--spawn x,y,z,yaw]
                          | remove <name>
  zenoh-config            create ros_data/zenoh/router.json5, to connect to another machine
  image [--distro D] [--dev] [--no-cache]
                          build ad-r1m-sim:<distro> (or ad-r1m-sim:<distro>-dev with --dev)
  build [--distro D]      dev mode: colcon build of your working copy inside the container
  config <preset> [opts]  show the services `up` would start, without starting them
  doctor                  check Docker, display, GPU, images and the data folder
  help                    this text

Presets (each one starts everything it needs, including the simulated robot):
  sim                  Gazebo + robot: controllers, twist_mux, EKF
  dead_reckoning       + static map->odom and an empty map (the robot's loc_blind)
  amcl                 + map server + AMCL on ros_data/maps/<world>.yaml
  slam                 + slam_toolbox (save the map with ./sim.sh save-map)
  nav_dead_reckoning   dead_reckoning + Nav2
  nav_amcl             amcl + Nav2
  nav_slam             slam + Nav2
  hil                  + IMU hardware-in-the-loop (Madgwick + HIL controller window)
  cuvslam_sim          robot with RealSense D435i for cuVSLAM on the Orin (world: depot)

Options for up / config:
  --world W            registry name (./sim.sh worlds list), or a Fuel URL (default: empty)
  --map M              amcl / nav_amcl: map name in ros_data/maps/, a path inside ros_data
                       (maps/saved/lab.yaml), or any .yaml on this PC (copied into ros_data/maps/).
                       Default: ros_data/maps/<world>.yaml
  --initial-pose x,y,yaw   amcl / nav_amcl: AMCL start pose in the map frame (default 0,0,0)
  --distro D           humble (default) or jazzy
  --rmw R              rmw_zenoh_cpp (default), rmw_fastrtps_cpp or rmw_cyclonedds_cpp
  --headless           no windows; sensors render without a display
  --no-gui             no Gazebo GUI / RViz windows (sensors still use the display)
  --no-teleop          no teleop window
  --dev                run your working copy instead of the image's code (./sim.sh build first)
  --gpu G              auto (default), wsl, nvidia, dri or none (software rendering, the same as
                       LIBGL_ALWAYS_SOFTWARE=1 in sim.env; try it if Gazebo/RViz crash on WSL)
  --profiles a,b       start these compose profiles instead of a preset (advanced)
  -d, --detach         run in the background (then ./sim.sh logs, ./sim.sh down)
  --dry-run            print the docker compose command instead of running it

Layers (for add / stop), on top of a simulation started with up:
  dead_reckoning       static map->odom and an empty map
  amcl                 map server + AMCL (map: --map, default ros_data/maps/<world>.yaml)
  slam                 slam_toolbox
  nav                  Nav2 only (add one map->odom source too: dead_reckoning, amcl or slam)
  nav_dead_reckoning   dead_reckoning + Nav2  (likewise nav_amcl, nav_slam)
  hil                  IMU hardware-in-the-loop
  e.g.  ./sim.sh up sim --world factory   then in a second terminal:  ./sim.sh add nav_amcl

Options for add:
  --map M, --initial-pose x,y,yaw   as for up (amcl layers)
  -d, --detach         run in the background (then ./sim.sh stop <layer>)
  --dry-run            print the docker compose command instead of running it
  World, distro, RMW, dev mode, GPU and namespace come from the running simulation.

Settings live in sim.env (ROS_DOMAIN_ID, SIM_DATA_DIR, ZENOH_ROUTER_PORT, ...); variables set in
your shell win.
EOF
}

# -- settings --------------------------------------------------------------------------------------

load_env() {
    # sim.env values for every variable not already set (shell and command line win)
    local line key value
    while IFS= read -r line || [ -n "$line" ]; do
        [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
        key="${BASH_REMATCH[1]}"
        value="${BASH_REMATCH[2]}"
        [ "$key" = COMPOSE_PROFILES ] && continue   # computed by this script
        value="${value%%[[:space:]]#*}"
        if [ -z "${!key+x}" ]; then
            eval "export $key=\"$value\""
        fi
    done < "$HERE/sim.env"
    case "$ROS_DISTRO" in
        humble|jazzy) ;;
        *) die "unsupported ROS_DISTRO=$ROS_DISTRO (humble or jazzy)" ;;
    esac
}

is_wsl() { grep -qi microsoft /proc/version 2>/dev/null; }

detect_gpu() {
    # LIBGL_ALWAYS_SOFTWARE=1 (sim.env or shell): no GPU override, so Mesa renders on the CPU.
    # Setting the variable alone isn't enough on WSL: compose.wsl.yaml's GALLIUM_DRIVER=d3d12
    # counts as a "software" driver for Mesa and still renders on the GPU.
    if [ "${LIBGL_ALWAYS_SOFTWARE:-0}" = 1 ]; then
        echo none
    elif is_wsl; then
        [ -e /dev/dxg ] && echo wsl || echo none
    elif command -v nvidia-smi > /dev/null && nvidia-smi -L > /dev/null 2>&1 \
            && "${DOCKER[@]}" info 2>/dev/null | grep -qi 'runtimes.*nvidia'; then
        echo nvidia
    elif [ -d /dev/dri ]; then
        echo dri
    else
        echo none
    fi
}

data_dir() {
    # SIM_DATA_DIR as an absolute path (relative paths are relative to this folder)
    case "$SIM_DATA_DIR" in
        /*) echo "$SIM_DATA_DIR" ;;
        *) (cd "$HERE" && mkdir -p "$SIM_DATA_DIR" && cd "$SIM_DATA_DIR" && pwd) ;;
    esac
}

prepare_data_dir() {
    local dir
    dir="$(data_dir)"
    if [ "$dir" != "$HERE/ros_data" ] && [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
        info "new data folder $dir: copying the defaults from $HERE/ros_data"
        cp -r "$HERE/ros_data/." "$dir/"
    fi
    # Created here so they belong to you (Docker would create missing ones as root)
    mkdir -p "$dir/log" "$dir/maps/saved" "$dir/worlds" "$dir/models" "$dir/assets" "$dir/zenoh"
    export SIM_DATA_DIR="$dir"
}

compose_files() {
    # prints the -f arguments: base, dev mode, GPU override
    local dev="$1" gpu="$2"
    printf '%s\n' -f "$HERE/compose.yaml"
    [ "$dev" = 1 ] && printf '%s\n' -f "$HERE/compose.dev.yaml"
    case "$gpu" in
        wsl|nvidia|dri) printf '%s\n' -f "$HERE/compose.$gpu.yaml" ;;
        none) ;;
        *) die "unknown --gpu $gpu (auto, wsl, nvidia, dri, none)" ;;
    esac
}

compose() {
    # compose <dev 0|1> <gpu> <compose args...>
    local dev="$1" gpu="$2"
    shift 2
    local files
    mapfile -t files < <(compose_files "$dev" "$gpu")
    local cmd=("${DOCKER[@]}" compose --project-directory "$HERE" "${files[@]}"
               --env-file "$HERE/sim.env" "$@")
    if [ "${DRY_RUN:-0}" = 1 ]; then
        echo "COMPOSE_PROFILES=${COMPOSE_PROFILES:-} ROS_DISTRO=$ROS_DISTRO WORLD=${WORLD:-} \\"
        printf '  %q' "${cmd[@]}"
        echo
    else
        "${cmd[@]}"
    fi
}

require_image() {
    local image="$1" hint="$2"
    [ "${DRY_RUN:-0}" = 1 ] && return 0
    "${DOCKER[@]}" image inspect "$image" > /dev/null 2>&1 \
        || die "image $image not found. Build it with: ./sim.sh image $hint"
}

allow_x11() {
    is_wsl && return 0      # WSLg accepts local connections
    if [ -z "${DISPLAY:-}" ]; then
        info "DISPLAY is not set: windows can't open. Use --headless, or run from a desktop session."
        return 0
    fi
    if command -v xhost > /dev/null; then
        xhost +SI:localuser:root > /dev/null 2>&1 || info "xhost failed: GUI windows may not open"
    else
        info "xhost not found (sudo apt install x11-xserver-utils): GUI windows may not open"
    fi
}

# -- presets ---------------------------------------------------------------------------------------

preset_profiles() {
    case "$1" in
        sim) echo sim ;;
        dead_reckoning) echo loc_blind ;;
        amcl) echo loc_amcl ;;
        slam) echo slam ;;
        nav_dead_reckoning) echo nav_blind ;;
        nav_amcl) echo nav_amcl ;;
        nav_slam) echo nav_slam ;;
        hil) echo hil ;;
        cuvslam_sim) echo cuvslam_sim ;;
        *) return 1 ;;
    esac
}

validate_profiles() {
    local profiles="$1" p families="" robot=0 realsense=0 nav=0
    for p in ${profiles//,/ }; do
        case "$p" in
            loc_blind|nav_blind) families+=" dead_reckoning" ;;
            loc_amcl|nav_amcl) families+=" amcl" ;;
            slam|nav_slam) families+=" slam" ;;
        esac
        case "$p" in
            sim|loc_*|slam|nav*|hil) robot=1 ;;
            cuvslam_sim) realsense=1 ;;
        esac
        [ "$p" = nav ] && nav=1
    done
    local unique
    unique="$(tr ' ' '\n' <<< "$families" | sed '/^$/d' | sort -u | tr '\n' ' ')"
    if [ "$(wc -w <<< "$unique")" -gt 1 ]; then
        die "only one map->odom source at a time, got: $unique"
    fi
    if [ "$robot" = 1 ] && [ "$realsense" = 1 ]; then
        die "cuvslam_sim replaces the base robot: don't combine it with other robot profiles"
    fi
    if [ "$nav" = 1 ] && [ -z "$unique" ]; then
        info "warning: 'nav' alone has no map->odom source; add loc_blind, loc_amcl or slam"
    fi
    if [ "$robot" = 0 ] && [ "$realsense" = 0 ]; then
        info "warning: no simulated robot in the selected profiles"
    fi
}

world_map_name() {
    local name="${1##*/}"
    echo "${name%.*}"
}

resolve_map() {
    # resolve_map <map>: check an AMCL map and print its path inside the container (/ros_data/...)
    #   name         -> ros_data/maps/<name>.yaml
    #   /ros_data/x  -> as is (container path)
    #   a file here  -> copied with its image into ros_data/maps/ unless it is already in ros_data
    #   other path   -> relative to the data folder (maps/saved/lab.yaml)
    local value="$1" file
    case "$value" in
        /ros_data/*) file="$SIM_DATA_DIR/${value#/ros_data/}" ;;
        */*|*.yaml)
            if [ -f "$value" ]; then file="$(realpath "$value")"; else file="$SIM_DATA_DIR/$value"; fi ;;
        *) file="$SIM_DATA_DIR/maps/$value.yaml" ;;
    esac
    [ -f "$file" ] || die "map $file not found. Available: $(cd "$SIM_DATA_DIR/maps" && ls *.yaml 2>/dev/null | tr '\n' ' ')"

    if [[ "$file" != "$SIM_DATA_DIR"/* ]]; then
        # Outside the data folder: the containers can't see it, copy map yaml + image in
        local image src dest_yaml dest_image
        image="$(sed -n 's/^image:[[:space:]]*//p' "$file" | tr -d "\"'" | tr -d '\r')"
        [ -n "$image" ] || die "$file has no 'image:' line, is it a map yaml?"
        case "$image" in /*) src="$image" ;; *) src="$(dirname "$file")/$image" ;; esac
        [ -f "$src" ] || die "map image $src (from $file) not found"
        dest_yaml="$SIM_DATA_DIR/maps/$(basename "$file")"
        dest_image="$SIM_DATA_DIR/maps/$(basename "$src")"
        local tmp
        tmp="$(mktemp)"
        sed "s|^image:.*|image: $(basename "$src")|" "$file" > "$tmp"
        for pair in "$tmp:$dest_yaml" "$src:$dest_image"; do
            if [ -e "${pair#*:}" ] && ! cmp -s "${pair%%:*}" "${pair#*:}"; then
                rm -f "$tmp"
                die "${pair#*:} already exists and is different: rename your map or remove that file"
            fi
        done
        cp "$tmp" "$dest_yaml"
        cp "$src" "$dest_image"
        rm -f "$tmp"
        info "copied map $file (+ $(basename "$src")) to $SIM_DATA_DIR/maps/"
        file="$dest_yaml"
    fi
    echo "/ros_data/${file#"$SIM_DATA_DIR"/}"
}

setup_amcl() {
    # setup_amcl <map> <pose>: export SIM_MAP and the initial pose for the AMCL service
    local map="$1" pose="$2"
    # Which map: --map, else an exported SIM_MAP, else ros_data/maps/<world>.yaml
    if [ -z "$map" ] && [ -n "${SIM_MAP:-}" ]; then
        map="$SIM_MAP"
    fi
    if [ -z "$map" ]; then
        local world_map
        world_map="$(world_map_name "${WORLD:-empty}")"
        if [ ! -f "$SIM_DATA_DIR/maps/$world_map.yaml" ]; then
            die "no map for world '$world_map': $SIM_DATA_DIR/maps/$world_map.yaml is missing.
  Pick one with --map <name|file.yaml>, or make one with SLAM (./sim.sh up slam --world ${WORLD:-empty},
  or ./sim.sh add slam on a running simulation), drive around, ./sim.sh save-map $world_map,
  then move ros_data/maps/saved/$world_map.* to ros_data/maps/"
        fi
        map="$world_map"
    fi
    SIM_MAP="$(resolve_map "$map")" || exit 1
    export SIM_MAP
    if [ -n "$pose" ]; then
        IFS=, read -r AMCL_X AMCL_Y AMCL_YAW <<< "$pose"
        export AMCL_X="${AMCL_X:-0.0}" AMCL_Y="${AMCL_Y:-0.0}" AMCL_YAW="${AMCL_YAW:-0.0}"
    fi
    info "AMCL map: $SIM_MAP | initial pose: ${AMCL_X:-0.0}, ${AMCL_Y:-0.0}, ${AMCL_YAW:-0.0}"
}

# -- layers: add / stop next to a running simulation -----------------------------------------------
#
# `add` runs `docker compose up --no-deps <services>`: only the layer's containers are created,
# attached and (on Ctrl-C) stopped; the simulator, GUI and teleop containers are left alone.

layer_services() {
    # layer_services <layer>: the compose services of a layer
    case "$1" in
        dead_reckoning) echo static_map_odom map_server_blind ;;
        amcl) echo localization_amcl ;;
        slam) echo slam ;;
        nav) echo nav ;;
        nav_dead_reckoning) echo static_map_odom map_server_blind nav ;;
        nav_amcl) echo localization_amcl nav ;;
        nav_slam) echo slam nav ;;
        hil) echo hil ;;
        *) return 1 ;;
    esac
}

service_layer() {
    # service_layer <service>: the layer a service belongs to
    case "$1" in
        static_map_odom|map_server_blind) echo dead_reckoning ;;
        localization_amcl) echo amcl ;;
        slam|nav|hil) echo "$1" ;;
        *) return 1 ;;
    esac
}

map_source() {
    # map_source <service>...: the map->odom source among them (dead_reckoning, amcl, slam), if any
    local s
    for s in "$@"; do
        case "$s" in
            static_map_odom|map_server_blind|localization_amcl|slam) service_layer "$s"; return ;;
        esac
    done
}

running_services() {
    # the services of this project with a running container, one per line (one-offs excluded)
    { "${DOCKER[@]}" ps --filter "label=com.docker.compose.project=$PROJECT" \
        --filter "label=com.docker.compose.oneoff=False" \
        --format '{{.Label "com.docker.compose.service"}}' 2>/dev/null || true; } | sort -u
}

running_layers() {
    # the layers with a running container, space separated
    local s layer layers=""
    for s in $(running_services); do
        layer="$(service_layer "$s")" || continue
        [[ " $layers " == *" $layer "* ]] || layers+="${layers:+ }$layer"
    done
    echo "$layers"
}

running_robot() {
    # the container ID of the running simulated robot (service sim or sim_realsense)
    local service id
    for service in sim sim_realsense; do
        id="$({ "${DOCKER[@]}" ps -q --filter "label=com.docker.compose.project=$PROJECT" \
            --filter "label=com.docker.compose.service=$service" 2>/dev/null || true; } | head -1)"
        if [ -n "$id" ]; then
            echo "$id"
            return 0
        fi
    done
    return 1
}

zenoh_port_busy() {
    # zenoh_port_busy: true if, with zenoh and a local router, something other than this
    # simulation's router already accepts connections on ZENOH_ROUTER_PORT (another zenoh router,
    # or on WSL with mirrored networking a Windows portproxy rule). The simulation's router can't
    # start then, and its nodes would talk to whatever is there.
    [ "$RMW_IMPLEMENTATION" = rmw_zenoh_cpp ] || return 1
    case "${ZENOH_ROUTER_IP:-localhost}" in
        localhost|127.*|"[::1]") ;;
        *) return 1 ;;      # the nodes use a router on another machine
    esac
    if running_services | grep -qx zenoh_router; then
        return 1            # that's ours
    fi
    timeout 2 bash -c ": > /dev/tcp/127.0.0.1/${ZENOH_ROUTER_PORT:-7447}" 2> /dev/null
}

zenoh_port_help() {
    echo "port ${ZENOH_ROUTER_PORT:-7447} is already taken on this PC, so the simulation's zenoh router can't start.
  Use another one: set ZENOH_ROUTER_PORT in sim.env (e.g. 7448), or free it.
  What holds it: ss -ltnp | grep ${ZENOH_ROUTER_PORT:-7447} (Linux)$(is_wsl && echo ",
  netsh.exe interface portproxy show all and netstat.exe -ano | grep ${ZENOH_ROUTER_PORT:-7447} (Windows)")"
}

inspect() {
    # inspect <container> <go template>
    "${DOCKER[@]}" inspect --format "$2" "$1"
}

robot_world() {
    # robot_world <container>: the world:= launch argument of the simulated robot
    { inspect "$1" '{{range .Config.Cmd}}{{println .}}{{end}}' 2>/dev/null || true; } \
        | sed -n 's/^world:=//p' | head -1
}

use_running_sim() {
    # use_running_sim <container>: take the running simulation's settings, so a layer joins it:
    # image, ROS network, namespace, data folder, world and compose files (dev mode, GPU).
    # Sets RUN_DEV and RUN_GPU and exports the rest (they win over the shell and sim.env).
    local id="$1" line files image data gpu endpoint='tcp/(.+):([0-9]+)"'
    while IFS= read -r line; do
        case "${line%%=*}" in
            ROS_DISTRO|RMW_IMPLEMENTATION|ROS_DOMAIN_ID|ROS_LOCALHOST_ONLY|CYCLONEDDS_URI|GZ_PARTITION|GZ_IP|ROBOT_NAMESPACE)
                export "$line" ;;
            ZENOH_CONFIG_OVERRIDE)
                # connect/endpoints=["tcp/<ip>:<port>"]: the layer joins the same zenoh router
                if [[ "$line" =~ $endpoint ]]; then
                    export ZENOH_ROUTER_IP="${BASH_REMATCH[1]}" ZENOH_ROUTER_PORT="${BASH_REMATCH[2]}"
                fi ;;
        esac
    done < <(inspect "$id" '{{range .Config.Env}}{{println .}}{{end}}')

    files="$(inspect "$id" '{{index .Config.Labels "com.docker.compose.project.config_files"}}')"
    RUN_DEV=0
    if [[ ",$files," == *"/compose.dev.yaml,"* ]]; then
        RUN_DEV=1
    fi
    RUN_GPU=none
    for gpu in wsl nvidia dri; do
        if [[ ",$files," == *"/compose.$gpu.yaml,"* ]]; then
            RUN_GPU="$gpu"
        fi
    done

    image="$(inspect "$id" '{{.Config.Image}}')"
    if [ "$RUN_DEV" = 1 ]; then
        export SIM_DEV_IMAGE="$image"
    else
        export SIM_IMAGE="$image"
    fi
    data="$(inspect "$id" '{{range .Mounts}}{{if eq .Destination "/ros_data"}}{{.Source}}{{end}}{{end}}')"
    if [ -d "$data" ]; then
        export SIM_DATA_DIR="$data"
    else
        info "warning: the simulation's data folder '$data' isn't visible here; using SIM_DATA_DIR"
    fi
    WORLD="$(robot_world "$id")"
    export WORLD
}

wait_healthy() {
    # wait_healthy <container>: wait until the simulated robot is up (its health check passes)
    local id="$1" state said=0
    while :; do
        state="$(inspect "$id" '{{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' \
            2>/dev/null)" || die "the simulation stopped"
        case "$state" in
            "true healthy"|"true ") return 0 ;;
            "true unhealthy")
                info "warning: the simulation's health check fails (no /odometry/filtered yet?): ./sim.sh logs sim"
                return 0 ;;
            "true "*) ;;
            *) die "the simulation stopped" ;;
        esac
        if [ "$said" = 0 ]; then
            info "waiting until the simulation is up (EKF publishing /odometry/filtered) ..."
            said=1
        fi
        sleep 3
    done
}

# -- commands --------------------------------------------------------------------------------------

cmd_up() {
    local mode="$1"
    shift
    local preset="" custom="" world="" distro="" rmw="" headless=0 gui=1 teleop=1 dev=0
    local gpu=auto detach=0 map="" pose=""
    DRY_RUN=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --world) world="${2:?--world needs a value}"; shift ;;
            --map) map="${2:?--map needs a value}"; shift ;;
            --initial-pose) pose="${2:?--initial-pose needs x,y,yaw}"; shift ;;
            --distro) distro="${2:?--distro needs a value}"; shift ;;
            --rmw) rmw="${2:?--rmw needs a value}"; shift ;;
            --headless) headless=1; gui=0; teleop=0 ;;
            --no-gui) gui=0 ;;
            --no-teleop) teleop=0 ;;
            --dev) dev=1 ;;
            --gpu) gpu="${2:?--gpu needs a value}"; shift ;;
            --profiles) custom="${2:?--profiles needs a value}"; shift ;;
            -d|--detach) detach=1 ;;
            --dry-run) DRY_RUN=1 ;;
            -h|--help) usage; exit 0 ;;
            -*) die "unknown option $1" ;;
            *) [ -z "$preset" ] || die "only one preset, got '$preset' and '$1'"; preset="$1" ;;
        esac
        shift
    done
    [ -n "$preset" ] || [ -n "$custom" ] || die "which preset? e.g. ./sim.sh $mode sim (see ./sim.sh help)"

    # A second `up` would take over the running simulation's containers (and recreate the
    # simulator if any setting differs, e.g. the world); layers go on top of it with `add`
    local robot_id
    if [ "$mode" = up ] && robot_id="$(running_robot)"; then
        local msg="a simulation is already running (world: $(robot_world "$robot_id")).
  To add localization, SLAM or Nav2 to it: ./sim.sh add <layer>   (see ./sim.sh help)
  To start a different one: ./sim.sh down first"
        if [ "$DRY_RUN" = 1 ]; then info "warning: $msg"; else die "$msg"; fi
    fi

    [ -n "$distro" ] && export ROS_DISTRO="$distro"
    [ -n "$rmw" ] && export RMW_IMPLEMENTATION="$rmw"
    load_env
    [ -n "$world" ] && export WORLD="$world"
    [ "$headless" = 1 ] && export HEADLESS=true

    local profiles
    if [ -n "$custom" ]; then
        profiles="$custom"
    else
        profiles="$(preset_profiles "$preset")" || die "unknown preset '$preset' (see ./sim.sh help)"
        [ "$preset" = hil ] && teleop=0     # the HIL controller window has its own keys
    fi
    validate_profiles "$profiles"
    [ "$gui" = 1 ] && profiles+=",gui"
    [ "$teleop" = 1 ] && profiles+=",teleop"
    profiles+=",$RMW_IMPLEMENTATION"
    export COMPOSE_PROFILES="$profiles"

    prepare_data_dir

    if [[ ",$profiles," == *",cuvslam_sim,"* ]]; then
        export WORLD="${WORLD:-depot}"
        export RVIZ_CONFIG="${RVIZ_CONFIG:-ad_r1m_perception_cuvslam/config/realsense_sim.rviz}"
        info "cuVSLAM runs on the Orin, not here. On the Orin:"
        info "  ros2 launch ad_r1m_perception_cuvslam vslam_single_realsense.launch.py"
        info "Both machines need ROS_DOMAIN_ID=$ROS_DOMAIN_ID and RMW $RMW_IMPLEMENTATION"
        [ "$RMW_IMPLEMENTATION" = rmw_zenoh_cpp ] \
            && info "  and connected zenoh routers (./sim.sh zenoh-config, see ad_r1m_gazebo/README.md)"
    fi
    if [[ ",$profiles," == *",loc_amcl,"* || ",$profiles," == *",nav_amcl,"* ]]; then
        setup_amcl "$map" "$pose"
    elif [ -n "$map" ] || [ -n "$pose" ]; then
        info "warning: --map / --initial-pose only apply to amcl and nav_amcl"
    fi

    [ "$gpu" = auto ] && gpu="$(detect_gpu)"
    info "profiles: $COMPOSE_PROFILES | distro: $ROS_DISTRO | world: ${WORLD:-default} | gpu: $gpu | dev: $dev"
    if [ "$mode" = config ]; then
        DRY_RUN=0 compose "$dev" "$gpu" config --services
        return
    fi

    if zenoh_port_busy; then
        # Otherwise every node waits forever for the others (e.g. spawn for /robot_description)
        if [ "$DRY_RUN" = 1 ]; then info "warning: $(zenoh_port_help)"; else die "$(zenoh_port_help)"; fi
    fi
    if [ "$dev" = 1 ]; then
        require_image "$SIM_DEV_IMAGE" "--dev --distro $ROS_DISTRO"
    else
        require_image "$SIM_IMAGE" "--distro $ROS_DISTRO"
    fi
    [ "$headless" = 1 ] || allow_x11
    local args=(up) status=0
    [ "$detach" = 1 ] && args+=(--detach)
    compose "$dev" "$gpu" "${args[@]}" || status=$?
    if [ "$detach" = 0 ] && [ "$DRY_RUN" = 0 ]; then
        # Ctrl-C stopped this command's services; layers from `add` run in their own terminals
        local left
        left="$(running_layers)"
        [ -z "$left" ] || info "still running (added with ./sim.sh add): $left. ./sim.sh down stops them"
    fi
    return "$status"
}

cmd_add() {
    local layer="" map="" pose="" detach=0
    DRY_RUN=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --map) map="${2:?--map needs a value}"; shift ;;
            --initial-pose) pose="${2:?--initial-pose needs x,y,yaw}"; shift ;;
            -d|--detach) detach=1 ;;
            --dry-run) DRY_RUN=1 ;;
            -h|--help) usage; exit 0 ;;
            --world|--distro|--rmw|--dev|--gpu|--headless|--no-gui|--no-teleop|--profiles)
                die "add takes $1 from the running simulation: set it on ./sim.sh up" ;;
            -*) die "unknown option $1" ;;
            *) [ -z "$layer" ] || die "only one layer, got '$layer' and '$1'"; layer="$1" ;;
        esac
        shift
    done
    [ -n "$layer" ] || die "which layer? e.g. ./sim.sh add amcl (see ./sim.sh help)"
    case "$layer" in
        sim|cuvslam_sim) die "$layer is a base, not a layer: start it with ./sim.sh up $layer" ;;
    esac
    local services
    services="$(layer_services "$layer")" || die "unknown layer '$layer' (see ./sim.sh help)"
    local svc
    read -r -a svc <<< "$services"

    local robot_id
    robot_id="$(running_robot)" \
        || die "no simulation is running. Start one first (e.g. ./sim.sh up sim --world depot), then add layers"
    use_running_sim "$robot_id"
    load_env
    prepare_data_dir

    # One container per service: refuse what already runs, and a second map->odom source
    local running s
    running="$(running_services)"
    for s in "${svc[@]}"; do
        if grep -qx "$s" <<< "$running"; then
            die "$(service_layer "$s") is already running. Stop it first: ./sim.sh stop $(service_layer "$s")"
        fi
    done
    local want have
    want="$(map_source "${svc[@]}")"
    # shellcheck disable=SC2086  # one service name per word
    have="$(map_source $running)"
    if [ -n "$want" ] && [ -n "$have" ]; then
        die "only one map->odom source at a time, and $have is running. Stop it first: ./sim.sh stop $have"
    fi
    if [[ " ${svc[*]} " == *" nav "* ]] && [ -z "$want$have" ]; then
        info "warning: Nav2 needs a map->odom source: add dead_reckoning, amcl or slam too"
    fi
    if [ "$RMW_IMPLEMENTATION" = rmw_zenoh_cpp ] && ! grep -qx zenoh_router <<< "$running"; then
        info "warning: no zenoh router is running: the layer won't find the simulation"
    fi

    if [[ " ${svc[*]} " == *" localization_amcl "* ]]; then
        setup_amcl "$map" "$pose"
    elif [ -n "$map" ] || [ -n "$pose" ]; then
        info "warning: --map / --initial-pose only apply to amcl and nav_amcl"
    fi
    export COMPOSE_PROFILES="$RMW_IMPLEMENTATION"   # services named on the command line always start

    info "adding $layer (${svc[*]}) | world: ${WORLD:-empty} | distro: $ROS_DISTRO | dev: $RUN_DEV"
    [ "$DRY_RUN" = 1 ] || wait_healthy "$robot_id"
    [[ " ${svc[*]} " == *" hil "* ]] && allow_x11     # the HIL controller opens a window
    local args=(up --no-deps)
    if [ "$detach" = 1 ]; then
        args+=(--detach)
    else
        info "Ctrl-C stops $layer only; the simulation keeps running"
    fi
    compose "$RUN_DEV" "$RUN_GPU" "${args[@]}" "${svc[@]}"
    [ "$detach" = 0 ] || [ "$DRY_RUN" = 1 ] || info "running in the background: ./sim.sh stop $layer"
}

cmd_stop() {
    local layer="${1:-}"
    [ -n "$layer" ] || die "which layer? e.g. ./sim.sh stop amcl (./sim.sh down stops everything)"
    case "$layer" in
        sim|cuvslam_sim) die "$layer is the base: ./sim.sh down stops the whole simulation" ;;
    esac
    local services svc
    services="$(layer_services "$layer")" || die "unknown layer '$layer' (see ./sim.sh help)"
    read -r -a svc <<< "$services"
    load_env
    export COMPOSE_PROFILES='*'
    compose 0 none rm --stop --force "${svc[@]}"
}

oneoff_options() {
    # oneoff_options [--distro D] [name]: options of shell / teleop / save-map. --distro applies
    # when no simulation runs (a running one decides). Sets ONEOFF_ARG to the name, if any.
    ONEOFF_ARG=""
    ONEOFF_DISTRO=""
    while [ $# -gt 0 ]; do
        case "$1" in
            --distro) ONEOFF_DISTRO="${2:?--distro needs a value}"; export ROS_DISTRO="$ONEOFF_DISTRO"; shift ;;
            -*) die "unknown option $1" ;;
            *) [ -z "$ONEOFF_ARG" ] || die "unexpected argument '$1'"; ONEOFF_ARG="$1" ;;
        esac
        shift
    done
}

run_oneoff() {
    # run_oneoff <service> [args...]: a one-off container on the simulation's ROS network. With a
    # simulation running it joins it, like `add`: same image (distro), RMW, ROS_DOMAIN_ID, zenoh
    # router, data folder, dev mode and GPU. Otherwise sim.env and the shell decide.
    local robot_id dev=0 gpu=""
    if robot_id="$(running_robot)"; then
        use_running_sim "$robot_id"
        dev="$RUN_DEV"
        gpu="$RUN_GPU"
        if [ -n "${ONEOFF_DISTRO:-}" ] && [ "$ONEOFF_DISTRO" != "$ROS_DISTRO" ]; then
            info "joining the running simulation ($ROS_DISTRO): --distro $ONEOFF_DISTRO ignored"
        fi
    fi
    load_env
    prepare_data_dir
    export COMPOSE_PROFILES="$RMW_IMPLEMENTATION"
    [ -n "$gpu" ] || gpu="$(detect_gpu)"
    if [ "$dev" = 1 ]; then
        require_image "$SIM_DEV_IMAGE" "--dev --distro $ROS_DISTRO"
    else
        require_image "$SIM_IMAGE" "--distro $ROS_DISTRO"
    fi
    compose "$dev" "$gpu" run --rm "$@"
}

cmd_worlds() {
    load_env
    prepare_data_dir
    # Host files given to `import` are copied into the data folder, which the container sees
    local args=() arg import_dir="$SIM_DATA_DIR/import"
    for arg in "$@"; do
        if [ -e "$arg" ] && [[ "$(realpath "$arg")" != "$SIM_DATA_DIR"/* ]]; then
            mkdir -p "$import_dir"
            cp -r "$arg" "$import_dir/"
            info "copied $arg to $import_dir/"
            arg="/ros_data/import/$(basename "$arg")"
        elif [ -e "$arg" ]; then
            arg="/ros_data/${arg#"$SIM_DATA_DIR"/}"
        fi
        args+=("$arg")
    done
    [ ${#args[@]} -gt 0 ] || args=(list)
    run_oneoff worlds "${args[@]}"
}

cmd_image() {
    local distro="" dev=0 extra=()
    while [ $# -gt 0 ]; do
        case "$1" in
            --distro) distro="${2:?--distro needs a value}"; shift ;;
            --dev) dev=1 ;;
            --no-cache) extra+=(--no-cache) ;;
            *) die "unknown option $1" ;;
        esac
        shift
    done
    [ -n "$distro" ] && export ROS_DISTRO="$distro"
    load_env
    local target=sim tag="$SIM_IMAGE"
    if [ "$dev" = 1 ]; then
        target=dev
        tag="$SIM_DEV_IMAGE"
    fi
    info "building $tag (target $target) from $REPO_ROOT; the first build takes a while"
    "${DOCKER[@]}" build -f "$HERE/Dockerfile" --target "$target" \
        --build-arg ROS_DISTRO="$ROS_DISTRO" -t "$tag" "${extra[@]}" "$REPO_ROOT"
}

cmd_build() {
    while [ $# -gt 0 ]; do
        case "$1" in
            --distro) export ROS_DISTRO="${2:?--distro needs a value}"; shift ;;
            *) die "unknown option $1" ;;
        esac
        shift
    done
    load_env
    prepare_data_dir
    export COMPOSE_PROFILES=oneoff
    require_image "$SIM_DEV_IMAGE" "--dev --distro $ROS_DISTRO"
    compose 1 none run --rm build
}

cmd_doctor() {
    load_env
    local ok=1
    echo "== Docker"
    if ! command -v "${DOCKER[0]}" > /dev/null; then
        echo "  docker not found: https://docs.docker.com/engine/install/"; ok=0
    elif ! "${DOCKER[@]}" info > /dev/null 2>&1; then
        echo "  cannot talk to the Docker daemon. Is it running? Is your user in the 'docker' group"
        echo "  (sudo usermod -aG docker \$USER, then log in again)? Or use DOCKER=\"sudo -E docker\"."
        ok=0
    else
        echo "  docker $("${DOCKER[@]}" version --format '{{.Server.Version}}')"
    fi
    local version
    version="$("${DOCKER[@]}" compose version --short 2>/dev/null || true)"
    if [ -z "$version" ]; then
        echo "  docker compose plugin not found"; ok=0
    else
        echo "  compose $version (2.20 or newer needed)"
    fi
    echo "== Display and GPU"
    if is_wsl; then
        echo "  WSL2 detected; WSLg: $([ -d /mnt/wslg ] && echo yes || echo no), /dev/dxg: $([ -e /dev/dxg ] && echo yes || echo no)"
    fi
    echo "  DISPLAY=${DISPLAY:-<not set>}"
    echo "  GPU override (auto): $(detect_gpu)"
    echo "  check rendering:  ./sim.sh shell   then   glxinfo -B   (llvmpipe = software, slow)"
    echo "== Images (ROS_DISTRO=$ROS_DISTRO)"
    local image
    for image in "$SIM_IMAGE" "$SIM_DEV_IMAGE"; do
        if "${DOCKER[@]}" image inspect "$image" > /dev/null 2>&1; then
            echo "  $image: present"
        else
            echo "  $image: missing (./sim.sh image$([ "$image" = "$SIM_DEV_IMAGE" ] && echo ' --dev'))"
        fi
    done
    echo "== Settings"
    echo "  data folder: $(data_dir)"
    echo "  RMW_IMPLEMENTATION=$RMW_IMPLEMENTATION ROS_DOMAIN_ID=$ROS_DOMAIN_ID GZ_PARTITION=$GZ_PARTITION"
    if [ "$RMW_IMPLEMENTATION" = rmw_zenoh_cpp ]; then
        echo "  zenoh: the router listens on port $ZENOH_ROUTER_PORT, the nodes connect to $ZENOH_ROUTER_IP:$ZENOH_ROUTER_PORT"
        if zenoh_port_busy; then
            echo "  $(zenoh_port_help)"
            ok=0
        fi
    fi
    [ "$ok" = 1 ] && echo "OK" || { echo "Some checks failed (see above)"; return 1; }
}

main() {
    local command="${1:-help}"
    [ $# -gt 0 ] && shift
    case "$command" in
        up) cmd_up up "$@" ;;
        add) cmd_add "$@" ;;
        stop) cmd_stop "$@" ;;
        config) cmd_up config "$@" ;;
        down|ps|logs)
            load_env
            export COMPOSE_PROFILES='*'    # every profile, whatever was started
            case "$command" in
                down) compose 0 none down --remove-orphans ;;
                ps) compose 0 none ps ;;
                logs) compose 0 none logs --follow "$@" ;;
            esac ;;
        shell|teleop)
            oneoff_options "$@"
            [ -z "$ONEOFF_ARG" ] || die "unexpected argument '$ONEOFF_ARG'"
            if [ "$command" = shell ]; then run_oneoff shell; else run_oneoff teleop_keyboard; fi ;;
        save-map)
            oneoff_options "$@"
            export MAP_NAME="$ONEOFF_ARG"
            run_oneoff save_map ;;
        worlds) cmd_worlds "$@" ;;
        zenoh-config)
            run_oneoff zenoh_config
            info "Edit ros_data/zenoh/router.json5: in connect.endpoints add the other machine's"
            info "router, e.g. \"tcp/192.168.1.42:7447\"; then set in sim.env:"
            info "  ZENOH_ROUTER_CONFIG=/ros_data/zenoh/router.json5" ;;
        image) cmd_image "$@" ;;
        build) cmd_build "$@" ;;
        doctor) cmd_doctor ;;
        help|-h|--help) usage ;;
        *) usage; die "unknown command '$command'" ;;
    esac
}

main "$@"
