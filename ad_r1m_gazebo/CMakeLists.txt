cmake_minimum_required(VERSION 3.8)
project(ad_r1m_gazebo)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

# Find dependencies
find_package(ament_cmake REQUIRED)
find_package(ament_cmake_python REQUIRED)

# Third-party models for the factory and aws_office worlds are no longer downloaded at build time
# (that broke offline/CI builds and wrote into the source tree). Fetch them at runtime with
#   ros2 run ad_r1m_gazebo sim_worlds.py fetch <world>      (Docker: ./sim.sh worlds fetch <world>)
# Sources and licences: config/classic_assets.yaml

if(BUILD_TESTING)
  find_package(ament_lint_auto REQUIRED)
  set(ament_cmake_cpplint_FOUND TRUE)
  ament_lint_auto_find_test_dependencies()
endif()

# Python module used by the launch files and scripts (world registry, Classic world converter)
ament_python_install_package(${PROJECT_NAME})

install(
  PROGRAMS scripts/sim_worlds.py scripts/port_classic_world.py
  DESTINATION lib/${PROJECT_NAME}
)

# Install directories
install(
  DIRECTORY config launch urdf worlds models
  DESTINATION share/${PROJECT_NAME}
)

ament_package()
