
# `ad_r1m_perception_cuvslam` ROS2 Package

This package provides the launch files and URDF descriptions needed to start and use the base navigation functionality of the AD_R1M platform together with NVIDIA® Isaac™ ROS Visual SLAM.  
Note: This is a *high‑level overview*. Full setup instructions and detailed documentation are available on the [official AD-R1M documentation page](https://developer.analog.com/docs/system-level/solutions/reference-designs/ad-r1m/index.html#getting-started).

## Prerequisites

### Hardware
- AD_R1M mobile robot platform
- NVIDIA® Jetson™ AGX Orin or any desktop station with an NVIDIA GPU  
  (setup instructions are provided only for the AGX Orin variant)
- Intel® RealSense™ camera(s)  
  (ZED cameras are also supported by NVIDIA Isaac ROS, but they are not part of our standard hardware setup. For ZED configuration details, see: https://nvidia-isaac-ros.github.io/getting_started/sensors/zed_setup.html)

### Software
- Intel RealSense drivers and ROS2 packages
- Isaac ROS Visual SLAM packages installed on your NVIDIA platform

### Simulation
- Gazebo Harmonic, on a PC (the easiest way is the Docker setup in `ad_r1m_gazebo/docker`)  
  A Gazebo model of AD‑R1M equipped with a Intel RealSense D435i is provided for testing AD‑R1M + Isaac ROS Visual SLAM functionality in simulation.
  cuVSLAM itself always runs on the Orin; the PC only simulates the robot and the camera.

All setup steps and requirements related to AD‑R1M and NVIDIA Isaac ROS Visual SLAM can be found on the official documentation page.

## Use Cases

### 1) Real Robot

After completing all setup steps from the official documentation:

- Calibrate the extrinsic parameters of your RealSense camera (depending on how it is mounted on the robot) using the file:  
  **urdf/single_realsense_calibration.urdf**

  Despite the file name, you may configure multiple RealSense cameras as long as you provide the appropriate static transforms.

```r
    <robot name="adrd_demo_ros2">
      <link name="ad_r1m_0/base_link" />

      <joint name="camera1" type="fixed">
        <parent link="ad_r1m_0/base_link"/>
        <child link="camera1_link"/>
        <origin xyz="0.335 0.0 0.0" rpy="0 0 0"/>
      </joint>
      ...
    </robot>
```

  The default values correspond to a camera mounted in front of the robot, above the ToF camera (0.335 m translation on the X-axis and zero rotation on all axes).

- On your NVIDIA® Jetson™ AGX Orin, run the Isaac ROS Docker container:

```r
    cd $ISAAC_ROS_WS/src/isaac_ros_common
    ./scripts/run_dev.sh -i ros2_humble.realsense.visualslam
```

- Inside the container:

```r
    source install/setup.sh
    ros2 launch ad_r1m_perception_cuvslam cuvslam_multirealsense.launch.py
```

This starts all required RealSense and Isaac ROS Visual SLAM nodes.

### 2) Simulation

The PC simulates the robot with the RealSense (Gazebo Harmonic); the Orin runs cuVSLAM on the
simulated images. The sim publishes exactly the topics `vslam_single_realsense.launch.py`
subscribes to (`/camera/infra1/*`, `/camera/infra2/*`, `/camera/imu`, plus `/clock` and TF),
so nothing changes on the Orin.

- Connect the host computer (running Gazebo) to the AGX Orin, preferably via Ethernet
  (the two 640x360 IR streams at 30 Hz are about 14 MB/s).

- Both machines must use the same RMW, the same `ROS_DOMAIN_ID` and, with zenoh, connected
  routers. See "Connecting to other machines" in `ad_r1m_gazebo/README.md`.

- Launch the simulation on the host, with Docker:

```r
    cd ad_r1m_gazebo/docker
    ./sim.sh image                  # once
    ./sim.sh up cuvslam_sim         # world: depot (textured, from Gazebo Fuel)
```

  or without Docker (Gazebo Harmonic installed, workspace built):

```r
    ros2 launch ad_r1m_perception_cuvslam robot_realsense_sim.launch.py world:=depot
```

  Visual SLAM needs texture: flat-coloured worlds such as `empty` give it nothing to track.
  `realsense_color:=true` / `realsense_depth:=true` also simulate the color and depth cameras.

- On the NVIDIA Jetson AGX Orin, run the Docker container:

```r
    cd $ISAAC_ROS_WS/src/isaac_ros_common
    ./scripts/run_dev.sh -i ros2_humble.realsense.visualslam
```

- Inside the container:

```r
    source install/setup.sh
    ros2 launch ad_r1m_perception_cuvslam vslam_single_realsense.launch.py
```

- Check on the Orin: `ros2 topic hz /camera/infra1/image_raw` (about 30 Hz times the
  simulation's real-time factor) and `ros2 run tf2_ros tf2_echo base_link camera_infra1_optical_frame`.

Simulation files in this package (used only by the simulation, never on the Orin):
`launch/robot_realsense_sim.launch.py`, `urdf/ad_r1m_realsense.urdf.xacro`, `urdf/_d435*.xacro`,
`config/gz_bridge_realsense.yaml`, `config/realsense_sim.rviz`.

## Configuration
Configuration files for RealSense cameras and Isaac ROS Visual SLAM parameters can be found in **config/**. 
- The setup using the real robot loads: *vslam_single_realsense.yaml*
- The simulation setup uses: *cuvslam_single_realsense.yaml*

More details on how to configure Isaac ROS Visual SLAM or RealSense parameters can be found at their official documentation pages:
- https://nvidia-isaac-ros.github.io/repositories_and_packages/isaac_ros_visual_slam/isaac_ros_visual_slam/index.html
- https://github.com/realsenseai/realsense-ros