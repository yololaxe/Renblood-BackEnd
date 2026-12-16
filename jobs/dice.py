import math
import random


def roll_parameters(data):
    if not isinstance(data, dict):
        return None
    low, high, mod = data.get("min", 1), data.get("max", 20), data.get("mod", 0)
    if (type(low) is not int or type(high) is not int or not 1 <= low <= high <= 100
            or type(mod) not in (int, float) or abs(mod) > 2**53 - 101 or not math.isfinite(mod)):
        return None
    return low, high, mod


def roll_event(low, high, modifier):
    return {"type": "dice_rolled", "value": random.randint(low, high) + modifier}
