#!/usr/bin/env python3
"""
Combined image preprocessing: flip vertically and fix encoding.
Reduces latency compared to chaining multiple nodes.

With target_encoding='mono8' a 16-bit AB (amplitude) image is log-scaled to 8 bits.
The ADTF3175D AB image is ~13-bit with most pixels below 100, so the plain
/256 mono16->mono8 conversion RTAB-Map applies leaves it almost black and
feature extraction fails. The mapping is fixed (not per-frame auto-exposure)
so the same surface looks the same in every frame, which loop closure needs.

Optional depth-based AB corrections (mono8 only, off by default). The driver publishes
depth and AB from the same sensor frame with the same stamp and pixel grid, so they
are paired with an exact-time sync:
- range_compensation: AB falls off ~1/d^2, so the same surface is ~4x darker at 2 m
  than at 1 m. AB * (d / range_ref)^2 approximates reflectivity, so a place looks the
  same when revisited from another distance. d is clamped to [range_min, range_max]
  so far, low-SNR pixels are not amplified without bound.
- mask_invalid_depth: AB is set to 0 where depth is 0 (invalidated), so features are
  not spent on pixels RTAB-Map would drop anyway (Vis/DepthAsMask).
"""

import array
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image
import message_filters
import numpy as np


class ImagePreprocess(Node):
    def __init__(self):
        super().__init__('image_preprocess')

        self.declare_parameter('input_topic', '/cam1/ab_image')
        self.declare_parameter('output_topic', '/cam1/ab_image_processed')
        self.declare_parameter('flip_vertical', True)
        self.declare_parameter('target_encoding', '')  # Empty = keep original
        self.declare_parameter('ab_max', 8191)  # saturation value for mono8 log scaling
        # Depth-based AB corrections (mono8 only), see module docstring
        self.declare_parameter('depth_topic', '/cam1/depth_image')
        self.declare_parameter('depth_scale', 0.001)  # depth units -> m (driver publishes mm)
        self.declare_parameter('range_compensation', False)
        self.declare_parameter('range_ref', 1.0)  # m, distance at which AB is left unchanged
        self.declare_parameter('range_min', 0.3)
        self.declare_parameter('range_max', 4.0)  # matches Vis/MaxDepth
        self.declare_parameter('mask_invalid_depth', False)

        input_topic = self.get_parameter('input_topic').value
        output_topic = self.get_parameter('output_topic').value
        self.flip_vertical = self.get_parameter('flip_vertical').value
        self.target_encoding = self.get_parameter('target_encoding').value
        ab_max = self.get_parameter('ab_max').value
        # Lookup table 0..65535 -> 0..255, log scale saturating at ab_max
        values = np.minimum(np.arange(65536, dtype=np.float64), ab_max)
        self.log_lut = (255.0 * np.log1p(values) / np.log1p(ab_max)).astype(np.uint8)

        self.range_compensation = self.get_parameter('range_compensation').value
        self.mask_invalid_depth = self.get_parameter('mask_invalid_depth').value
        self.depth_scale = self.get_parameter('depth_scale').value
        self.range_ref = self.get_parameter('range_ref').value
        self.range_min = self.get_parameter('range_min').value
        self.range_max = self.get_parameter('range_max').value
        use_depth = self.target_encoding == 'mono8' and (
            self.range_compensation or self.mask_invalid_depth)

        self.publisher = self.create_publisher(Image, output_topic, 10)
        if use_depth:
            depth_topic = self.get_parameter('depth_topic').value
            self.ab_sub = message_filters.Subscriber(self, Image, input_topic)
            self.depth_sub = message_filters.Subscriber(self, Image, depth_topic)
            # Same stamp on both (one sensor frame), so exact-time sync
            self.sync = message_filters.TimeSynchronizer([self.ab_sub, self.depth_sub], 10)
            self.sync.registerCallback(self.publish_log_scaled)
        else:
            self.subscription = self.create_subscription(
                Image,
                input_topic,
                self.image_callback,
                10
            )

        self.get_logger().info(
            f'Preprocessing: {input_topic} -> {output_topic} '
            f'(flip={self.flip_vertical}, encoding={self.target_encoding or "keep"}'
            + (f', depth={depth_topic}, range_compensation={self.range_compensation}, '
               f'mask_invalid_depth={self.mask_invalid_depth}' if use_depth else '') + ')'
        )

    def image_callback(self, msg):
        if self.target_encoding == 'mono8' and msg.encoding in ['mono16', '16UC1']:
            self.publish_log_scaled(msg)
            return

        out_msg = Image()
        out_msg.header = msg.header
        out_msg.height = msg.height
        out_msg.width = msg.width
        out_msg.is_bigendian = msg.is_bigendian
        out_msg.step = msg.step

        # Fix encoding if needed (16UC1 -> mono16)
        if self.target_encoding:
            out_msg.encoding = self.target_encoding
        else:
            out_msg.encoding = msg.encoding

        # Flip if needed
        if self.flip_vertical:
            # Determine dtype
            if msg.encoding in ['mono8', '8UC1']:
                dtype = np.uint8
                channels = 1
            elif msg.encoding in ['mono16', '16UC1']:
                dtype = np.uint16
                channels = 1
            elif msg.encoding in ['rgb8', 'bgr8']:
                dtype = np.uint8
                channels = 3
            elif msg.encoding == '32FC1':
                dtype = np.float32
                channels = 1
            else:
                # Unknown encoding, just pass through with encoding fix
                out_msg.data = msg.data
                self.publisher.publish(out_msg)
                return

            # Flip
            if channels == 1:
                img = np.frombuffer(msg.data, dtype=dtype).reshape(msg.height, msg.width)
            else:
                img = np.frombuffer(msg.data, dtype=dtype).reshape(msg.height, msg.width, channels)

            img_flipped = np.flipud(img)
            # array.array, not bytes: rclpy checks bytes element by element (~25 ms per 512 KB)
            out_msg.data = array.array('B', img_flipped.tobytes())
        else:
            out_msg.data = msg.data

        self.publisher.publish(out_msg)

    @staticmethod
    def to_uint16(msg):
        dtype = np.dtype(np.uint16).newbyteorder('>' if msg.is_bigendian else '<')
        return np.frombuffer(msg.data, dtype=dtype).reshape(msg.height, msg.step // 2)[:, :msg.width]

    def publish_log_scaled(self, msg, depth_msg=None):
        img = self.to_uint16(msg)
        if depth_msg is not None:
            depth = self.to_uint16(depth_msg)
            if self.range_compensation:
                d = np.clip(depth.astype(np.float32) * np.float32(self.depth_scale),
                            self.range_min, self.range_max)
                # No depth -> no estimate: leave the pixel unchanged (or masked below)
                gain = np.where(depth == 0, np.float32(1.0), (d / np.float32(self.range_ref)) ** 2)
                img = np.minimum(img * gain, 65535).astype(np.uint16)
            if self.mask_invalid_depth:
                img = np.where(depth == 0, 0, img).astype(np.uint16)
        if self.flip_vertical:
            img = np.flipud(img)

        out_msg = Image()
        out_msg.header = msg.header
        out_msg.height = msg.height
        out_msg.width = msg.width
        out_msg.encoding = 'mono8'
        out_msg.is_bigendian = False
        out_msg.step = msg.width
        # array.array, not bytes: rclpy checks bytes element by element (~25 ms per 512 KB)
        out_msg.data = array.array('B', np.ascontiguousarray(self.log_lut[img]).tobytes())
        self.publisher.publish(out_msg)


def main(args=None):
    rclpy.init(args=args)
    node = ImagePreprocess()
    rclpy.spin(node)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
