import json
import math
import time

try:
    import serial  # pyserial, only needed when use_serial is True
except ImportError:
    serial = None


class RoArmController:
    """Controls the RoArm over USB serial or Wi-Fi.

    Motion commands are fire-and-forget: they are sent and the code moves on
    straight away instead of waiting for the arm's reply. Waiting for a reply
    (readline with a 1 s timeout) was what made the arm lag behind the hand.
    """

    PUMP_JOINT = 4        # wrist pitch
    ELBOW_JOINT = 3       # elbow
    ROLL_JOINT = 5        # wrist roll
    GRIPPER_JOINT = 6

    # Pump poses: {joint: angle in degrees}
    PUMP_UP = {PUMP_JOINT: 0, ELBOW_JOINT: 90}
    PUMP_DOWN = {PUMP_JOINT: 30, ELBOW_JOINT: 20}
    PUMPS = 3                 # only used by the old timed pump()

    SPEED = 40                # raise these if the arm still trails behind your hand
    ACC = 10

    WIGGLE_DEG = 30

    GRIPPER_ANGLES = {
        "rock": 254.8,       # gripper fully closed
        "paper": 171.3,      # gripper fully open
        "scissors": 232.2,   # gripper half open
    }

    def __init__(self, host, use_serial, serial_port, serial_baud=115200, timeout=5):
        self.host = host
        self.use_serial = use_serial
        self.serial_port = serial_port
        self.serial_baud = serial_baud
        self.timeout = timeout
        self._ser = None
        self._http = None
        self._connected = True
        self._handling_loss = False   # stops stop() from looping back into the loss handler

        if self.use_serial:
            if serial is None:
                raise ImportError("pyserial is required for serial mode: pip install pyserial")
            ser = serial.Serial()
            ser.port = serial_port
            ser.baudrate = serial_baud
            ser.timeout = 1
            ser.dtr = False       # keep DTR/RTS low so opening the port doesn't reset the board
            ser.rts = False
            ser.open()
            self._ser = ser
            time.sleep(0.5)       # let the port settle
        else:
            import requests
            self._http = requests.Session()   # keep-alive: much faster than a new connection per command

    # ---------- transport ----------

    def send(self, command, wait_reply=False, timeout=None):
        """Send one JSON command. Only waits for the arm's answer if wait_reply=True.

        Raises if the command did NOT go through."""
        if not self._connected and not self._handling_loss:
            if not self.recover():
                raise ConnectionError("arm connection is lost and recovery failed")

        try:
            if self.use_serial:
                if not wait_reply:
                    self._ser.reset_input_buffer()          # drop feedback we are not reading
                self._ser.write((json.dumps(command, separators=(",", ":")) + "\n").encode("utf-8"))
                self._ser.flush()
                if wait_reply:
                    return self._ser.readline().decode("utf-8", errors="ignore")
                return None

            url = f"http://{self.host}/js?json={json.dumps(command)}"
            return self._http.get(url, timeout=timeout or self.timeout).text
        except Exception as e:
            self._handle_connection_loss(e)
            raise   # tell the caller the command did NOT go through

    def _handle_connection_loss(self, error):
        """Report the error and try an emergency stop."""
        if self._handling_loss:       # already inside a loss handler (stop() failed too)
            return
        self._handling_loss = True
        print(f"ERROR: connection to arm lost ({error})")
        try:
            self.stop()   # best effort; harmless if the link is truly dead
        except Exception:
            pass
        finally:
            self._connected = False
            self._handling_loss = False

    def recover(self):
        """Call after the connection is back: go to the known safe state."""
        print("Recovering: moving to ready pose...")
        self._connected = True        # let ready() send; it flips back to False if it fails
        self._connected = self.ready()
        return self._connected

    def close(self):
        """Release the serial port / HTTP session."""
        if self._ser is not None and self._ser.is_open:
            self._ser.close()
        if self._http is not None:
            self._http.close()

    def _move(self, joint, angle):
        self.send({"T": 121, "joint": joint, "angle": angle, "spd": self.SPEED, "acc": self.ACC})

    def _pose(self, pose):
        for joint, angle in pose.items():
            self._move(joint, angle)

    # ---------- encoder feedback ----------

    def read_joint_angles(self, timeout=2.0):
        """Read measured RoArm-M3 joint positions (degrees) using T=105.

        The firmware replies with T=1051 and radian fields b/s/e/t/r/g.
        This reads feedback from the hardware; it does not reuse commanded angles.
        """
        if self.use_serial:
            self._ser.reset_input_buffer()
            self._ser.write(b'{"T":105}\n')
            self._ser.flush()
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                raw = self._ser.readline().decode("utf-8", errors="ignore").strip()
                if not raw:
                    continue
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if data.get("T") == 1051:
                    keys = {1: "b", 2: "s", 3: "e", 4: "t", 5: "r", 6: "g"}
                    missing = [key for key in keys.values() if key not in data]
                    if missing:
                        raise RuntimeError(f"Incomplete RoArm feedback; missing {missing}")
                    return {joint: math.degrees(float(data[key])) for joint, key in keys.items()}
            raise TimeoutError("No RoArm-M3 encoder feedback received for T=105")

        # Wi-Fi firmware returns the feedback JSON in the HTTP response.
        raw = self.send({"T": 105}, wait_reply=True)
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Invalid RoArm feedback response: {raw!r}") from exc
        if data.get("T") != 1051:
            raise RuntimeError(f"Unexpected RoArm feedback response: {data!r}")
        keys = {1: "b", 2: "s", 3: "e", 4: "t", 5: "r", 6: "g"}
        missing = [key for key in keys.values() if key not in data]
        if missing:
            raise RuntimeError(f"Incomplete RoArm feedback; missing {missing}")
        return {joint: math.degrees(float(data[key])) for joint, key in keys.items()}

    def detect_displayed_move(self, tolerance_deg=12.0):
        """Identify the displayed move from measured gripper encoder angle.

        GRIPPER_ANGLES must be calibrated for this specific M3. If feedback is
        not close enough to one configured pose, fail closed and return None.
        """
        measured = self.read_joint_angles()
        gripper = measured[self.GRIPPER_JOINT]
        move, target = min(
            self.GRIPPER_ANGLES.items(),
            key=lambda item: abs(item[1] - gripper),
        )
        error = abs(target - gripper)
        print(f"[arm feedback] gripper={gripper:.1f} deg; nearest={move} ({error:.1f} deg error)")
        return move if error <= tolerance_deg else None

    # ---------- motions ----------

    def ready(self):
        """Send the arm back to its initial position (also locks the motors again after stop())."""
        try:
            self.send({"T": 210, "cmd": 1})   # torque on (no effect if already on)
            self.send({"T": 100})
            time.sleep(1)
            return True
        except Exception as e:
            print(f"ready() failed: {e}")
            return False

    def pump_down(self):
        """One half of a pump: go down. Returns immediately, so it can follow the hand live."""
        self._pose(self.PUMP_DOWN)

    def pump_up(self):
        """Other half of a pump: come back up. Returns immediately."""
        self._pose(self.PUMP_UP)

    def pump(self):
        """Old timed 3-pump countdown (used when there is no hand tracker)."""
        try:
            for _ in range(self.PUMPS):
                self.pump_down()
                time.sleep(0.4)
                self.pump_up()
                time.sleep(0.4)
            return True
        except Exception as e:
            print(f"pump() failed: {e}")
            return False

    def show(self, move):
        """Move the gripper to display the chosen gesture."""
        self._move(self.GRIPPER_JOINT, self.GRIPPER_ANGLES[move])
        if move == "scissors":
            time.sleep(0.3)
            self._move(self.ROLL_JOINT, -self.WIGGLE_DEG)
        return True

    def stop(self):
        """EMERGENCY STOP: release motor torque so all motion stops immediately."""
        try:
            self.send({"T": 210, "cmd": 0}, timeout=1.0)   # 210 = lock/unlock motors; cmd=0 = torque off (VERIFY value)
            print("STOP: motor torque released.")
            return True
        except Exception as e:
            print(f"STOP FAILED (connection lost?): {e}")
            return False


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import config

    arm = RoArmController(config.ARM_HOST, config.ARM_USE_SERIAL, config.SERIAL_PORT)
    arm.ready()
    arm.pump()
    arm.show("scissors")
    time.sleep(1)
    arm.ready()
    arm.close()