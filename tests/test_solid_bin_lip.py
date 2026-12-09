"""
Tests for the lip and recess of solid bins, issue #234: a light lip widens a thinner wall into it with a chamfer, the
straight one only offered for solid bins goes without, and the walls around a recess are at least as thick as a
straight lip.
"""

import pytest

from tests.test_lip_height import lip

CLEARANCE = 0.025
# the lip's inside from the grid line, 2.15 mm, a straight lip's wall is that less the clearance, 1.9 mm
LIP_WALL = lip.const.BIN_LIP_WALL_THICKNESS


def test_light_straight_is_only_offered_for_solid_bins():
    assert lip.lipTypes(True) == [lip.LIP_TYPE_LIGHT, lip.LIP_TYPE_LIGHT_STRAIGHT, lip.LIP_TYPE_FULL]
    assert lip.lipTypes(False) == [lip.LIP_TYPE_LIGHT, lip.LIP_TYPE_FULL]


def test_every_lip_type_can_be_saved():
    assert set(lip.lipTypes(True)) == set(lip.LIP_TYPES)


def test_a_solid_bins_light_lip_has_the_chamfer_back():
    assert lip.hasLipBottomChamfer(True, lip.LIP_TYPE_LIGHT)


def test_a_solid_bins_light_straight_lip_goes_without_the_chamfer():
    assert not lip.hasLipBottomChamfer(True, lip.LIP_TYPE_LIGHT_STRAIGHT)


@pytest.mark.parametrize("lipType", [lip.LIP_TYPE_LIGHT, lip.LIP_TYPE_LIGHT_STRAIGHT])
def test_other_bins_keep_the_chamfer_holding_the_lip_over_their_cavity(lipType):
    """A config can still pair light straight with a hollow or shelled bin, it builds like light"""
    assert lip.hasLipBottomChamfer(False, lipType)


def test_a_light_lips_inside_is_the_lip_wall_in_from_the_grid_line():
    # the bin outline stands the clearance in from the grid line
    assert lip.lightLipInnerInset(CLEARANCE) == pytest.approx(LIP_WALL - CLEARANCE)
    assert lip.lightLipInnerInset(CLEARANCE) == pytest.approx(0.19)


def test_a_straight_lip_thickens_a_thinner_recess_wall_to_its_own():
    assert lip.recessWallThickness(0.12, True, lip.LIP_TYPE_LIGHT_STRAIGHT, CLEARANCE) == pytest.approx(LIP_WALL - CLEARANCE)


def test_a_recess_wall_thicker_than_a_straight_lip_stays():
    assert lip.recessWallThickness(0.4, True, lip.LIP_TYPE_LIGHT_STRAIGHT, CLEARANCE) == pytest.approx(0.4)


@pytest.mark.parametrize("hasLip, lipType", [
    (True, lip.LIP_TYPE_LIGHT),
    (True, lip.LIP_TYPE_FULL),
    (False, lip.LIP_TYPE_LIGHT_STRAIGHT),
])
def test_other_recess_walls_take_the_wall_thickness(hasLip, lipType):
    """A light lip's chamfer and a full lip's support lead into a thinner wall, without a lip nothing hangs over"""
    assert lip.recessWallThickness(0.12, hasLip, lipType, CLEARANCE) == pytest.approx(0.12)


def test_a_recess_above_the_floor_keeps_its_depth():
    assert lip.recessDepth(1.0, 2.0) == pytest.approx(1.0)


@pytest.mark.parametrize("depth", [1.9, 10.0])
def test_a_recess_reaching_the_floor_goes_down_to_it(depth):
    """The floor is as thick as a hollow bin's, 1 mm, from there the recess follows the bin height"""
    assert lip.recessDepth(depth, 2.0) is None
