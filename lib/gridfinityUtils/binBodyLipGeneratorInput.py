import adsk.core, adsk.fusion, traceback
import math

from . import const
from .dim import Dim

# the socket's inner wall goes straight down, then a chamfer under it widens into a thinner bin wall
LIP_TYPE_LIGHT = 'Light'
# for solid bins, the socket's inner wall goes straight down to the bin top without the chamfer. Other bins keep it,
# the lip would overhang their cavity, so it's only offered for solid ones, see lipTypes
LIP_TYPE_LIGHT_STRAIGHT = 'Light straight'
# the original Gridfinity profile, narrowing at 45 degrees to its inner tip with a support under it
LIP_TYPE_FULL = 'Full'
LIP_TYPES = [LIP_TYPE_LIGHT, LIP_TYPE_LIGHT_STRAIGHT, LIP_TYPE_FULL]

def lipTypes(isSolid: bool) -> list[str]:
    """The lip types a bin of the type can have, light straight only differs from light for solid bins"""
    return LIP_TYPES if isSolid else [lipType for lipType in LIP_TYPES if lipType != LIP_TYPE_LIGHT_STRAIGHT]

def hasLipBottomChamfer(isSolid: bool, lipType: str) -> bool:
    """
    Whether a thinner wall is widened into the lip by a chamfer under it, all but a solid bin's light straight lip.
    A full lip has its support instead and a wall as thick as the lip needs none, see binBodyGenerator
    """
    return not (isSolid and lipType == LIP_TYPE_LIGHT_STRAIGHT)

def lightLipInnerInset(xyClearance: float) -> float:
    """How far the inside of a light lip is in from the bin outline, see binBodyLipGenerator.lipInnerInset"""
    return const.BIN_LIP_WALL_THICKNESS - xyClearance

def recessWallThickness(wallThickness: float, hasLip: bool, lipType: str, xyClearance: float) -> float:
    """
    The walls around a solid bin's recess. A light straight lip has no chamfer leading into a thinner wall, the walls
    are at least as thick as it, so it goes straight down into them
    """
    if hasLip and lipType == LIP_TYPE_LIGHT_STRAIGHT:
        return max(wallThickness, lightLipInnerInset(xyClearance))
    return wallThickness

def recessDepth(depth: float, topZ: float) -> float | None:
    """
    How deep a solid bin's recess is cut from the body top at topZ, none when it goes down to the floor, where it
    follows the bin height like a hollow bin's cavity
    """
    return depth if depth < topZ - const.BIN_COMPARTMENT_BOTTOM_THICKNESS else None

def lipTopTrimHeight(isTrimmed: bool) -> float:
    """How much is cut off the lip top to leave it flat, none leaves the sharp edge of the original profile"""
    return const.BIN_LIP_TOP_RECESS_HEIGHT if isTrimmed else 0

# the lip's sharp top is put on a step of this, the socket raised to it
LIP_SHARP_TOP_STEP = 0.01

def lipSharpTop(xyClearance: float) -> float:
    """
    How far the sharp top of the lip stands above the bin wall. The 45 degree face of the socket, which starts the
    clearance out from the grid line, meets the outer wall, the clearance in from it, twice the clearance below the
    socket top, see binBodyLipGenerator.lipSocketTop. That is the base height less (1 + sqrt(2)) times the clearance,
    4.396mm at the default clearance, rounded to the nearest step, 4.4mm, the socket moving with it
    """
    exact = const.BIN_BASE_HEIGHT - (1 + math.sqrt(2)) * xyClearance
    return round(exact / LIP_SHARP_TOP_STEP) * LIP_SHARP_TOP_STEP

def lipHeight(isTrimmed: bool, xyClearance: float) -> float:
    """How far the lip stands above the bin wall, its sharp top, see lipSharpTop. A trimmed lip is cut flat below it"""
    return min(lipSharpTop(xyClearance), const.BIN_LIP_EXTRA_HEIGHT - lipTopTrimHeight(isTrimmed))

class BinBodyLipGeneratorInput():
    def __init__(self):
        self.wallThickness = const.BIN_LIP_WALL_THICKNESS
        self.hasLip = False
        self.hasLipNotches = False
        self.lipType = LIP_TYPE_LIGHT
        # cut off the top to leave it flat, see lipTopTrimHeight
        self.topTrimHeight = const.BIN_LIP_TOP_RECESS_HEIGHT
        self.binCornerFilletRadius = const.BIN_CORNER_FILLET_RADIUS
        self.originZ = None
        # grid cells of a shaped bin, see BinBodyGeneratorInput.shapeCells
        self.shapeCells = None
        self.shapeCellsPerFoot = 1

    @property
    def baseWidth(self) -> Dim:
        return self._baseWidth

    @baseWidth.setter
    def baseWidth(self, value: Dim | float):
        self._baseWidth = Dim.asLength(value)

    @property
    def baseLength(self) -> Dim:
        return self._baseLength

    @baseLength.setter
    def baseLength(self, value: Dim | float):
        self._baseLength = Dim.asLength(value)

    @property
    def binWidth(self) -> float:
        return self._binWidth

    @binWidth.setter
    def binWidth(self, value: float):
        self._binWidth = value

    @property
    def binLength(self) -> float:
        return self._binLength

    @binLength.setter
    def binLength(self, value: float):
        self._binLength = value

    @property
    def binCornerFilletRadius(self) -> float:
        return self._binCornerFilletRadius

    @binCornerFilletRadius.setter
    def binCornerFilletRadius(self, value: float):
        self._binCornerFilletRadius = value

    @property
    def xyClearance(self) -> float:
        return self._xyClearance

    @xyClearance.setter
    def xyClearance(self, value: float):
        self._xyClearance = value

    @property
    def wallThickness(self) -> float:
        return self._wallThickness

    @wallThickness.setter
    def wallThickness(self, value: float):
        self._wallThickness = value

    @property
    def hasLipNotches(self) -> bool:
        return self._hasLipNotches

    @hasLipNotches.setter
    def hasLipNotches(self, value: bool):
        self._hasLipNotches = value

    @property
    def origin(self) -> adsk.core.Point3D:
        return self._originUnit

    @origin.setter
    def origin(self, value: adsk.core.Point3D):
        self._originUnit = value

    @property
    def originZ(self) -> Dim:
        """Drives the origin height for Fusion, falls back to the origin point when not set"""
        return Dim.length(self.origin.z) if self._originZ is None else self._originZ

    @originZ.setter
    def originZ(self, value: Dim):
        self._originZ = value
