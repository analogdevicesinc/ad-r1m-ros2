.. _ad-r1m-realsense-gazebo:

10) AD-R1M Gazebo simulation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

This simulation includes an Intel\ |reg| RealSense\ |tm| D435i (two infrared cameras and the IMU, optionally color and depth) mounted in front of the AD-R1M platform.

**Running gazebo simulation**

The simulation (Gazebo Harmonic) runs on a PC; NVIDIA\ |reg| Isaac\ |tm| ROS Visual SLAM runs on
the NVIDIA\ |reg| Jetson\ |tm| AGX Orin. The simulated camera publishes the same topics the Orin
launch file subscribes to (``/camera/infra1/*``, ``/camera/infra2/*``, ``/camera/imu``), so
nothing changes on the Orin.

With Docker on the PC (see :ref:`gazebo-simulation-docker`):

.. code-block:: bash

    cd ad-r1m-ros2/ad_r1m_gazebo/docker
    ./sim.sh image              # once
    ./sim.sh up cuvslam_sim     # RealSense robot in the textured "depot" world

Without Docker (Gazebo Harmonic installed and the workspace built):

.. code-block:: bash

    ros2 launch ad_r1m_perception_cuvslam robot_realsense_sim.launch.py world:=depot

Visual SLAM needs texture to track: use textured worlds such as ``depot``, not flat-coloured
ones such as ``empty``. Other worlds can be imported with ``./sim.sh worlds import`` (Gazebo
Classic worlds, for example from https://github.com/leonhartyao/gazebo_models_worlds_collection,
are converted) or loaded from https://app.gazebosim.org.

Both machines need the same RMW and ``ROS_DOMAIN_ID`` and, with zenoh, connected routers (see
"Connecting to other machines" in ``ad_r1m_gazebo/README.md``). 

On NVIDIA\ |reg| Jetson\ |tm| AGX Orin run the docker container in a new terminal:

.. code-block:: bash

     cd $ISAAC_ROS_WS/src/isaac_ros_common
    ./scripts/run_dev.sh -i ros2_humble.realsense.visualslam

Inside the Docker container launch Isaac ROS Visual SLAM:

.. code-block:: bash

    source install/setup.sh
    ros2 launch ad_r1m_perception_cuvslam vslam_single_realsense.launch.py

Bellow is an example of Isaac ROS Visual SLAM running with the AD-R1M + Intel RealSense D435i Gazebo simulation:

.. figure:: figures/simulation_demo.gif
    :alt: AD-R1M and Isaac ROS Visual SLAM demo
    :align: center
    :width: 800px