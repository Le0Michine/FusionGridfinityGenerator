import adsk.core, adsk.fusion, traceback
import html
import os
import pathlib
import time
import math


from ...lib import configUtils
from ...lib import tagUtils
from ...lib import settingsUtils
from ...lib import fusion360utils as futil
from ... import config
from ...lib.gridfinityUtils import commonUtils
from ...lib.gridfinityUtils import const
from ...lib.gridfinityUtils import labelGenerator
from ...lib.gridfinityUtils.binBodyLipGeneratorInput import LIP_TYPES, LIP_TYPE_LIGHT, lipHeight, lipTypes
from ...lib.gridfinityUtils import compartmentLayout
from ...lib.gridfinityUtils import binShape
from ...lib.gridfinityUtils import binGrid
from ...lib.gridfinityUtils import wallCreases
from .inputState import InputState
from . import binBuilder
from .binBuilder import BIN_TYPE_HOLLOW, BIN_TYPE_SHELLED, BIN_TYPE_SOLID
from ...lib.ui.commandUiState import CommandUiState
from ...lib.ui.defaultsButtons import addDefaultsButtonRow, defaultsButtonsHandlers, DEFAULTS_SAVE, DEFAULTS_FACTORY_RESET
from ...lib.ui.buttonRow import addButtonRow
from ...lib.ui import configButtons
from ...lib.ui import selection
from ...lib.ui import browserPages
from ...lib.ui.infoPage import addInfoPage, infoPageHandlers, warningLine
from ...lib.ui.unsupportedDesignTypeException import UnsupportedDesignTypeException
from ...lib.ui import errorPalette
from ...lib import errorReport
from ...lib import rebuildUtils
from ...lib import configJson
from ...lib import defaultSettings
from ...lib import i18n

# what the dialog starts with before saved defaults, see lib/defaultSettings.py
DEFAULT_STATE = configJson.stateFromJson(configJson.GENERATOR_BIN, InputState, defaultSettings.BIN)

app = adsk.core.Application.get()
ui = app.userInterface


# *** The command identity information. ***
CMD_ID = f'{config.COMPANY_NAME}_{config.ADDIN_NAME}_cmdBin'
CMD_NAME = 'Gridfinity bin'
# shown on hover over the button, the first paragraph says what it makes, the second how
CMD_Description = ('Creates a gridfinity bin that drops into a baseplate.\n\n'
    'Set its size in base and height units, then pick a hollow, shelled or solid body with a stacking lip, '
    'compartments, a scoop, a label tab and magnet or screw holes in its feet. '
    'A custom shape fills odd spots like a tetris piece.')

commandUIState = CommandUiState(CMD_NAME)
actualDimensionsTableUiState = CommandUiState(CMD_NAME)
# pockets drawn in the compartments drawing, see compartmentLayout
compartmentPockets: list[dict] = []
# cells of a custom shaped bin, see binShape, empty while the bin is a plain rectangle
binShapeCells: list[tuple[int, int]] = []
# config the dialog opens with next, see startWithConfig
pendingConfig: dict | None = None
# a body of the bin the dialog opens to rebuild next, see startRebuild, and the entity token of the one the open
# dialog rebuilds, every preview is undone, the token finds the body again after. None while it makes a new bin
pendingRebuildBody: adsk.fusion.BRepBody | None = None
rebuildBodyToken: str | None = None
# features after the rebuilt bin that need a look, shown once the dialog closes
rebuildNotes: list[str] = []
# the info text of the open dialog, the page asks for it once loaded
dialogInfo = ''
# how the open dialog came to be, for the log and the report of a failed build, see buildWorkflow
WORKFLOW_NEW = 'New bin'
WORKFLOW_CLONE = 'Clone from the settings window'
WORKFLOW_REBUILD = 'Rebuild in place from the settings window'
dialogWorkflow = WORKFLOW_NEW
# configs loaded from a file into the open dialog
loadedConfigs: list[str] = []
# bodies of the last build, selected and centered in the view when the dialog closes on OK, see command_destroy
builtBodies: list[adsk.fusion.BRepBody] = []

# Specify that the command will be promoted to the panel.
IS_PROMOTED = True

# TODO *** Define the location where the command button will be created. ***
# This is done by specifying the workspace, the tab, and the panel, and the
# command it will be inserted beside. Not providing the command to position it
# will insert it at the end.
WORKSPACE_ID = 'FusionSolidEnvironment'
PANEL_ID = 'SolidCreatePanel'
COMMAND_BESIDE_ID = 'ScriptsManagerCommand'

# Resource location for command icons, here we assume a sub folder in this directory named "resources".
ICON_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', '')
# picture under the description on hover, like Fusion's own commands
TOOL_CLIP_PATH = os.path.join(ICON_FOLDER, 'toolclip.png')
# the lip profile of each lip type in its dropdown, drawn by tools/lipTypeIcons.py
LIP_TYPE_ICON_FOLDER = os.path.join(ICON_FOLDER, 'lipTypes')

CONFIG_FOLDER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'commandConfig')
UI_INPUT_DEFAULTS_CONFIG_PATH = os.path.join(CONFIG_FOLDER_PATH, "ui_input_defaults.json")
COMPARTMENTS_HTML_URL = browserPages.pageUrl(__file__, 'compartments.html')
SHAPE_HTML_URL = browserPages.pageUrl(__file__, 'shape.html')

# Local list of event handlers used to maintain a reference so
# they are not released and garbage collected.
local_handlers = []

# Constants
BIN_BASIC_SIZES_GROUP = "bin_basic_sizes_group"
BIN_DIMENSIONS_GROUP = "bin_dimensions_group"
BIN_FEATURES_GROUP = "bin_features_group"
BIN_COMPARTMENTS_GROUP_ID = 'compartments_group'
BIN_SCOOP_GROUP_ID = 'bin_scoop_group'
BIN_TAB_FEATURES_GROUP_ID = 'bin_tab_features_group'
BIN_BASE_FEATURES_GROUP_ID = 'bin_base_features_group'
USER_CHANGES_GROUP_ID = 'user_changes_group'
PREVIEW_GROUP_ID = 'preview_group'
INFO_GROUP = 'info_group'

BIN_BASE_WIDTH_UNIT_INPUT_ID = 'base_width_unit'
BIN_BASE_LENGTH_UNIT_INPUT_ID = 'base_length_unit'
BIN_HEIGHT_UNIT_INPUT_ID = 'height_unit'
BIN_XY_CLEARANCE_INPUT_ID = 'bin_xy_tolerance'
BIN_WIDTH_INPUT_ID = 'bin_width'
BIN_LENGTH_INPUT_ID = 'bin_length'
# half size feet all over, otherwise sizes ending in a half get a row of half feet, see binGrid
BIN_HALF_GRID_INPUT_ID = 'half_grid'
BIN_HEIGHT_INPUT_ID = 'bin_height'
BIN_REAL_DIMENSIONS_TABLE = "real_dimensions"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH = "total_real_width"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH = "total_real_length"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT = "total_real_height"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH_INCHES = "total_real_width_inches"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH_INCHES = "total_real_length_inches"
BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT_INCHES = "total_real_height_inches"
BIN_WALL_THICKNESS_INPUT_ID = 'bin_wall_thickness'
BIN_RECESS_DEPTH_INPUT_ID = 'bin_recess_depth'
BIN_SHELL_ROUNDED_INPUT_ID = 'bin_shell_rounded'
BIN_GENERATE_BASE_INPUT_ID = 'bin_generate_base'
BIN_GENERATE_BODY_INPUT_ID = 'bin_generate_body'
BIN_JOINT_ORIGINS_INPUT_ID = 'bin_joint_origins'
BIN_PLACEMENT_INPUT_ID = 'bin_placement'
BIN_SCREW_HOLES_INPUT_ID = 'bin_screw_holes'
BIN_MAGNET_CUTOUTS_INPUT_ID = 'bin_magnet_cutouts'
BIN_MAGNET_CUTOUTS_TABS_INPUT_ID = 'bin_magnet_cutouts_tabs'
BIN_SCREW_DIAMETER_INPUT = 'screw_diameter'
BIN_MAGNET_DIAMETER_INPUT = 'magnet_diameter'
BIN_MAGNET_HEIGHT_INPUT = 'magnet_height'
BIN_HAS_SCOOP_INPUT_ID = 'bin_has_scoop'
BIN_SCOOP_MAX_RADIUS_INPUT_ID = 'bin_scoop_max_radius'
BIN_HAS_TAB_INPUT_ID = 'bin_has_tab'
BIN_TAB_LENGTH_INPUT_ID = 'bin_tab_length'
BIN_TAB_WIDTH_INPUT_ID = 'bin_tab_width'
BIN_TAB_POSITION_INPUT_ID = 'bin_tab_position'
BIN_TAB_ANGLE_INPUT_ID = 'bin_tab_angle'
BIN_TAB_HOLLOW_INPUT_ID = 'bin_tab_hollow'
BIN_TAB_HOLLOW_SIDES_INPUT_ID = 'bin_tab_hollow_sides'
BIN_TAB_TOP_ANGLE_INPUT_ID = 'bin_tab_top_angle'
BIN_TAB_TOP_OFFSET_INPUT_ID = 'bin_tab_top_offset'
BIN_TAB_LABEL_TEXT_INPUT_ID = 'bin_tab_label_text'
BIN_TAB_LABEL_ICON_INPUT_ID = 'bin_tab_label_icon'
BIN_TAB_LABEL_STYLE_INPUT_ID = 'bin_tab_label_style'
BIN_TAB_LABEL_BOLD_INPUT_ID = 'bin_tab_label_bold'
BIN_WITH_LIP_INPUT_ID = 'with_lip'
BIN_WITH_LIP_NOTCHES_INPUT_ID = 'with_lip_notches'
BIN_LIP_TYPE_INPUT_ID = 'lip_type'
BIN_LIP_TOP_TRIMMED_INPUT_ID = 'lip_top_trimmed'
# long walls folded in to stiffen them, see wallCreases
BIN_CREASES_INPUT_ID = 'wall_creases'
BIN_CREASE_DEPTH_INPUT_ID = 'wall_crease_depth'
BIN_CREASE_MIN_LENGTH_INPUT_ID = 'wall_crease_min_length'
BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID = 'wall_crease_max_panel_length'
BIN_CREASE_MIN_HEIGHT_INPUT_ID = 'wall_crease_min_height'
# replaced by the drawing, still read from defaults saved before it
LEGACY_COMPARTMENTS_GRID_TYPE_ID = 'compartments_grid_type'
LEGACY_COMPARTMENTS_GRID_TYPE_CUSTOM = 'Custom grid'
BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID = 'compartments_grid_w'
BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID = 'compartments_grid_l'
GRID_CELLS_MAX = 100
# the same page twice, a row with the grid size and a drawing to pick compartment shapes, labels and depths,
# the drawing shown on request as it takes space. Fusion doesn't resize a browser input once it's shown
BIN_COMPARTMENTS_SHOW_LAYOUT_ID = 'compartments_show_layout'
BIN_COMPARTMENTS_GRID_BROWSER_ID = 'compartments_grid_browser'
BIN_COMPARTMENTS_BROWSER_ID = 'compartments_browser'
COMPARTMENTS_PAGE_GRID = 'grid'
COMPARTMENTS_PAGE_LAYOUT = 'layout'
BIN_TYPE_DROPDOWN_ID = 'bin_type'
# a drawing of the bin's cells to leave some out, like a tetris piece, shown with the checkbox
BIN_SHAPE_CUSTOM_ID = 'custom_shape'
BIN_SHAPE_BROWSER_ID = 'shape_browser'
SHAPE_NOTE = 'Compartments, scoop and label tab are not built for custom shapes yet'

# InputState fields kept as they are in the dialog state, see getInputsState
STATE_INPUT_IDS = {
    'baseWidth': BIN_BASE_WIDTH_UNIT_INPUT_ID,
    'baseLength': BIN_BASE_LENGTH_UNIT_INPUT_ID,
    'heightUnit': BIN_HEIGHT_UNIT_INPUT_ID,
    'xyClearance': BIN_XY_CLEARANCE_INPUT_ID,
    'binWidth': BIN_WIDTH_INPUT_ID,
    'binLength': BIN_LENGTH_INPUT_ID,
    'binHeight': BIN_HEIGHT_INPUT_ID,
    'isHalfGrid': BIN_HALF_GRID_INPUT_ID,
    'wallThickness': BIN_WALL_THICKNESS_INPUT_ID,
    'binType': BIN_TYPE_DROPDOWN_ID,
    'isShellRounded': BIN_SHELL_ROUNDED_INPUT_ID,
    'recessDepth': BIN_RECESS_DEPTH_INPUT_ID,
    'generateBase': BIN_GENERATE_BASE_INPUT_ID,
    'generateBody': BIN_GENERATE_BODY_INPUT_ID,
    'hasJointOrigins': BIN_JOINT_ORIGINS_INPUT_ID,
    'placement': BIN_PLACEMENT_INPUT_ID,
    'hasScrewHoles': BIN_SCREW_HOLES_INPUT_ID,
    'screwHoleDiameter': BIN_SCREW_DIAMETER_INPUT,
    'hasMagnetCutouts': BIN_MAGNET_CUTOUTS_INPUT_ID,
    'hasMagnetCutoutsTabs': BIN_MAGNET_CUTOUTS_TABS_INPUT_ID,
    'magnetCutoutDiameter': BIN_MAGNET_DIAMETER_INPUT,
    'magnetCutoutDepth': BIN_MAGNET_HEIGHT_INPUT,
    'hasLip': BIN_WITH_LIP_INPUT_ID,
    'hasLipNotches': BIN_WITH_LIP_NOTCHES_INPUT_ID,
    'lipType': BIN_LIP_TYPE_INPUT_ID,
    'isLipTopTrimmed': BIN_LIP_TOP_TRIMMED_INPUT_ID,
    'hasScoop': BIN_HAS_SCOOP_INPUT_ID,
    'scoopMaxRadius': BIN_SCOOP_MAX_RADIUS_INPUT_ID,
    'hasTab': BIN_HAS_TAB_INPUT_ID,
    'tabLength': BIN_TAB_LENGTH_INPUT_ID,
    'tabWidth': BIN_TAB_WIDTH_INPUT_ID,
    'tabPosition': BIN_TAB_POSITION_INPUT_ID,
    'tabTopOffset': BIN_TAB_TOP_OFFSET_INPUT_ID,
    'isTabHollow': BIN_TAB_HOLLOW_INPUT_ID,
    'isTabOpenThroughSides': BIN_TAB_HOLLOW_SIDES_INPUT_ID,
    'labelText': BIN_TAB_LABEL_TEXT_INPUT_ID,
    'labelIcon': BIN_TAB_LABEL_ICON_INPUT_ID,
    'labelStyle': BIN_TAB_LABEL_STYLE_INPUT_ID,
    'isLabelBold': BIN_TAB_LABEL_BOLD_INPUT_ID,
    'hasCreases': BIN_CREASES_INPUT_ID,
    'creaseDepth': BIN_CREASE_DEPTH_INPUT_ID,
    'creaseMinLength': BIN_CREASE_MIN_LENGTH_INPUT_ID,
    'creaseMaxPanelLength': BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID,
    'creaseMinHeight': BIN_CREASE_MIN_HEIGHT_INPUT_ID,
}
# angles are kept as the expression typed in, see CommandUiState.onInputUpdate
STATE_ANGLE_INPUT_IDS = {
    'tabOverhangAngle': BIN_TAB_ANGLE_INPUT_ID,
    'tabTopAngle': BIN_TAB_TOP_ANGLE_INPUT_ID,
}

INFO_BROWSER = 'info_page'
INPUT_CHANGES_BUTTONS_BROWSER = 'input_changes_buttons'
CONFIG_BUTTONS_BROWSER = 'config_buttons'
PRESERVE_CHAGES_RADIO_GROUP = 'preserve_changes'
PRESERVE_CHAGES_RADIO_GROUP_PRESERVE = 'Preserve inputs'
PRESERVE_CHAGES_RADIO_GROUP_RESET = 'Reset inputs after creation'
RESET_CHAGES_INPUT = 'reset_changes'
SHOW_PREVIEW_INPUT = 'show_preview'
SHOW_PREVIEW_MANUAL_INPUT = 'show_preview_manual'
PREVIEW_TIME_INPUT = 'preview_time'

INFO_TEXT = ("<b>Help:</b> Info for inputs can be found "
             "<a href=\"https://github.com/Le0Michine/FusionGridfinityGenerator/wiki/Bin-generator-options\">"
             "Here on our GitHub</a>.")

def infoText():
    version = tagUtils.getGeneratorVersion()
    return f"{i18n.value(INFO_TEXT)}<br><span style=\"color:#808080; font-size:small\">{i18n.t('common.version', version=version)}</span>" if version else i18n.value(INFO_TEXT)

def refreshUi():
    global commandUIState
    commandUIState.forceUIRefresh()
    update_actual_bin_dimensions()
    # before the inputs that depend on the shape
    normalizeShapeCells()
    onChangeValidate()
    normalizeCompartmentPockets()
    refreshCompartmentsDrawing()
    refreshShapeDrawing()

def initDefaultUiState():
    global commandUIState
    global actualDimensionsTableUiState
    global compartmentPockets
    global binShapeCells
    commandUIState.initValue(INFO_GROUP, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_BASIC_SIZES_GROUP, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_DIMENSIONS_GROUP, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_FEATURES_GROUP, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_COMPARTMENTS_GROUP_ID, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_COMPARTMENTS_SHOW_LAYOUT_ID, DEFAULT_STATE.showCompartmentsLayout, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_SCOOP_GROUP_ID, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_TAB_FEATURES_GROUP_ID, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(BIN_BASE_FEATURES_GROUP_ID, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(USER_CHANGES_GROUP_ID, True, adsk.core.GroupCommandInput.classType())
    commandUIState.initValue(PREVIEW_GROUP_ID, True, adsk.core.GroupCommandInput.classType())

    commandUIState.initValue(BIN_BASE_WIDTH_UNIT_INPUT_ID, DEFAULT_STATE.baseWidth, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_BASE_LENGTH_UNIT_INPUT_ID, DEFAULT_STATE.baseLength, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_HEIGHT_UNIT_INPUT_ID, DEFAULT_STATE.heightUnit, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_XY_CLEARANCE_INPUT_ID, DEFAULT_STATE.xyClearance, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_WIDTH_INPUT_ID, DEFAULT_STATE.binWidth, adsk.core.FloatSpinnerCommandInput.classType())
    commandUIState.initValue(BIN_LENGTH_INPUT_ID, DEFAULT_STATE.binLength, adsk.core.FloatSpinnerCommandInput.classType())
    commandUIState.initValue(BIN_HALF_GRID_INPUT_ID, DEFAULT_STATE.isHalfGrid, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_SHAPE_CUSTOM_ID, DEFAULT_STATE.hasCustomShape, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_PLACEMENT_INPUT_ID, DEFAULT_STATE.placement, adsk.core.DropDownCommandInput.classType())
    commandUIState.initValue(BIN_HEIGHT_INPUT_ID, DEFAULT_STATE.binHeight, adsk.core.ValueCommandInput.classType())

    commandUIState.initValue(BIN_GENERATE_BODY_INPUT_ID, DEFAULT_STATE.generateBody, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_TYPE_DROPDOWN_ID, DEFAULT_STATE.binType, adsk.core.DropDownCommandInput.classType())
    commandUIState.initValue(BIN_SHELL_ROUNDED_INPUT_ID, DEFAULT_STATE.isShellRounded, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_WALL_THICKNESS_INPUT_ID, DEFAULT_STATE.wallThickness, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_RECESS_DEPTH_INPUT_ID, DEFAULT_STATE.recessDepth, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_WITH_LIP_INPUT_ID, DEFAULT_STATE.hasLip, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_WITH_LIP_NOTCHES_INPUT_ID, DEFAULT_STATE.hasLipNotches, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_LIP_TYPE_INPUT_ID, DEFAULT_STATE.lipType, adsk.core.DropDownCommandInput.classType())
    commandUIState.initValue(BIN_LIP_TOP_TRIMMED_INPUT_ID, DEFAULT_STATE.isLipTopTrimmed, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_CREASES_INPUT_ID, DEFAULT_STATE.hasCreases, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_CREASE_DEPTH_INPUT_ID, DEFAULT_STATE.creaseDepth, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_CREASE_MIN_LENGTH_INPUT_ID, DEFAULT_STATE.creaseMinLength, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID, DEFAULT_STATE.creaseMaxPanelLength, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_CREASE_MIN_HEIGHT_INPUT_ID, DEFAULT_STATE.creaseMinHeight, adsk.core.ValueCommandInput.classType())

    commandUIState.initValue(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID, DEFAULT_STATE.compartmentsX, adsk.core.IntegerSpinnerCommandInput.classType())
    commandUIState.initValue(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID, DEFAULT_STATE.compartmentsY, adsk.core.IntegerSpinnerCommandInput.classType())

    commandUIState.initValue(BIN_HAS_SCOOP_INPUT_ID, DEFAULT_STATE.hasScoop, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_SCOOP_MAX_RADIUS_INPUT_ID, DEFAULT_STATE.scoopMaxRadius, adsk.core.ValueCommandInput.classType())

    commandUIState.initValue(BIN_HAS_TAB_INPUT_ID, DEFAULT_STATE.hasTab, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_LENGTH_INPUT_ID, DEFAULT_STATE.tabLength, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_WIDTH_INPUT_ID, DEFAULT_STATE.tabWidth, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_POSITION_INPUT_ID, DEFAULT_STATE.tabPosition, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_ANGLE_INPUT_ID, angleExpression(DEFAULT_STATE.tabOverhangAngle), adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_HOLLOW_INPUT_ID, DEFAULT_STATE.isTabHollow, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_HOLLOW_SIDES_INPUT_ID, DEFAULT_STATE.isTabOpenThroughSides, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_TOP_ANGLE_INPUT_ID, angleExpression(DEFAULT_STATE.tabTopAngle), adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_TOP_OFFSET_INPUT_ID, DEFAULT_STATE.tabTopOffset, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_LABEL_TEXT_INPUT_ID, DEFAULT_STATE.labelText, adsk.core.StringValueCommandInput.classType())
    commandUIState.initValue(BIN_TAB_LABEL_ICON_INPUT_ID, DEFAULT_STATE.labelIcon, adsk.core.DropDownCommandInput.classType())
    commandUIState.initValue(BIN_TAB_LABEL_STYLE_INPUT_ID, DEFAULT_STATE.labelStyle, adsk.core.DropDownCommandInput.classType())
    commandUIState.initValue(BIN_TAB_LABEL_BOLD_INPUT_ID, DEFAULT_STATE.isLabelBold, adsk.core.BoolValueCommandInput.classType())

    commandUIState.initValue(BIN_GENERATE_BASE_INPUT_ID, DEFAULT_STATE.generateBase, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_JOINT_ORIGINS_INPUT_ID, DEFAULT_STATE.hasJointOrigins, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_SCREW_HOLES_INPUT_ID, DEFAULT_STATE.hasScrewHoles, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_SCREW_DIAMETER_INPUT, DEFAULT_STATE.screwHoleDiameter, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_MAGNET_CUTOUTS_INPUT_ID, DEFAULT_STATE.hasMagnetCutouts, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_MAGNET_CUTOUTS_TABS_INPUT_ID, DEFAULT_STATE.hasMagnetCutoutsTabs, adsk.core.BoolValueCommandInput.classType())
    commandUIState.initValue(BIN_MAGNET_DIAMETER_INPUT, DEFAULT_STATE.magnetCutoutDiameter, adsk.core.ValueCommandInput.classType())
    commandUIState.initValue(BIN_MAGNET_HEIGHT_INPUT, DEFAULT_STATE.magnetCutoutDepth, adsk.core.ValueCommandInput.classType())

    compartmentPockets = list(DEFAULT_STATE.compartmentPockets)
    binShapeCells = list(DEFAULT_STATE.shapeCells)
    recordedDefaults = configUtils.readJsonConfig(UI_INPUT_DEFAULTS_CONFIG_PATH)
    if recordedDefaults is not None and recordedDefaults.get('static_ui') is not None:
        staticUiState = recordedDefaults['static_ui']
        futil.log(f'{CMD_NAME} Found previously saved default values, restoring {staticUiState}')
        try:
            commandUIState.initValues(staticUiState)
            futil.log(f'{CMD_NAME} Successfully restored default values')
        except Exception as err:
            futil.log(f'{CMD_NAME} Failed to restore default values, err: {err}')
        try:
            if isinstance(recordedDefaults.get('compartments'), list):
                # pockets only count with the layout shown, the grid is uniform otherwise
                if commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID):
                    compartmentPockets = recordedDefaults['compartments']
            elif staticUiState.get(LEGACY_COMPARTMENTS_GRID_TYPE_ID, {}).get('value') == LEGACY_COMPARTMENTS_GRID_TYPE_CUSTOM:
                # the custom grid table saved before the drawing, its rows become pockets
                compartmentPockets = compartmentLayout.fromTableRows(recordedDefaults.get('compartments_table'), fullCompartmentDepth() / 10)
                commandUIState.initValue(BIN_COMPARTMENTS_SHOW_LAYOUT_ID, True, adsk.core.BoolValueCommandInput.classType())
                futil.log(f'{CMD_NAME} Restored compartments from the saved custom grid table')
        except Exception as err:
            futil.log(f'{CMD_NAME} Failed to restore compartments, err: {err}')
        commandUIState.removeValue(LEGACY_COMPARTMENTS_GRID_TYPE_ID)
        if commandUIState.getState(BIN_SHAPE_CUSTOM_ID) and isinstance(recordedDefaults.get('shape'), list):
            binShapeCells = recordedDefaults['shape']
    futil.log(f'{CMD_NAME} UI state initialized')

def getErrorMessage(text = "An unknown error occurred, please validate your inputs and try again"):
    stackTrace = traceback.format_exc()
    return f"{i18n.value(text)}:<br>{stackTrace}"

def showErrorInMessageBox(text = "An unknown error occurred, please validate your inputs and try again"):
    if ui:
        ui.messageBox(getErrorMessage(text), i18n.t('common.error', name=i18n.value(CMD_NAME)))

# Executed when add-in is run.
def start():
    try:
        futil.log(f'{CMD_NAME} Command Start Event')
        addinConfig = configUtils.readConfig(CONFIG_FOLDER_PATH)

        # Create a command Definition.
        cmd_def = ui.commandDefinitions.itemById(CMD_ID)
        if not cmd_def:
            cmd_def = ui.commandDefinitions.addButtonDefinition(CMD_ID, i18n.value(CMD_NAME), i18n.value(CMD_Description), ICON_FOLDER)
            if os.path.isfile(TOOL_CLIP_PATH):
                cmd_def.toolClipFilename = TOOL_CLIP_PATH

            # Define an event handler for the command created event. It will be called when the button is clicked.
            futil.add_handler(cmd_def.commandCreated, command_created)

            # ******** Add a button into the UI so the user can run the command. ********
            # Get the target workspace the button will be created in.
            workspace = ui.workspaces.itemById(WORKSPACE_ID)

            # Get the panel the button will be created in.
            panel = workspace.toolbarPanels.itemById(PANEL_ID)

            # Create the button command control in the UI after the specified existing command.
            control = panel.controls.addCommand(cmd_def, COMMAND_BESIDE_ID, False)

            # Specify if the command is promoted to the main toolbar.
            control.isPromoted = addinConfig['UI'].getboolean('is_promoted')
        initDefaultUiState()
        ui.statusMessage = ""
    except Exception as err:
        futil.log(f'{CMD_NAME} Error occurred at the start, {err}, {getErrorMessage()}')
        ui.statusMessage = i18n.t('common.failed_to_initialize', name=i18n.value(CMD_NAME))
        showErrorInMessageBox(i18n.t('common.critical_error_occurred_at_the', name=i18n.value(CMD_NAME)))

# Executed when add-in is stopped.
def stop():
    futil.log(f'{CMD_NAME} Command Stop Event')
    # Get the various UI elements for this command
    workspace = ui.workspaces.itemById(WORKSPACE_ID)
    panel = workspace.toolbarPanels.itemById(PANEL_ID)
    command_control: adsk.core.CommandControl = panel.controls.itemById(CMD_ID)
    command_definition = ui.commandDefinitions.itemById(CMD_ID)

    addinConfig = configUtils.readConfig(CONFIG_FOLDER_PATH)
    addinConfig['UI']['is_promoted'] = 'yes' if command_control.isPromoted else 'no'
    configUtils.writeConfig(addinConfig, CONFIG_FOLDER_PATH)

    # Delete the button command control
    if command_control:
        command_control.deleteMe()

    # Delete the command definition
    if command_definition:
        command_definition.deleteMe()

def render_actual_bin_dimensions_table(inputs: adsk.core.CommandInputs):
    global actualDimensionsTableUiState
    actualDimensionsTable = inputs.addTableCommandInput(BIN_REAL_DIMENSIONS_TABLE, i18n.t('bin.actual_dimensions'), 3, "1:1:1")
    rows = [[
        (BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH, i18n.t('bin.width')),
        (BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH, i18n.t('bin.length')),
        (BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT, i18n.t('bin.height')),
    ]]
    # a document in inches shows them in inches too, on a line of their own
    if isDocumentInInches():
        rows.append([
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH_INCHES, i18n.t('bin.width_in_inches')),
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH_INCHES, i18n.t('bin.length_in_inches')),
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT_INCHES, i18n.t('bin.height_in_inches')),
        ])
    for (row, cells) in enumerate(rows):
        for (column, (inputId, name)) in enumerate(cells):
            cell = actualDimensionsTable.commandInputs.addStringValueInput(inputId, "", name)
            cell.isReadOnly = True
            actualDimensionsTableUiState.registerCommandInput(cell)
            actualDimensionsTableUiState.initValue(cell.id, "", cell.objectType)
            actualDimensionsTable.addCommandInput(cell, row, column)
    actualDimensionsTable.tooltip = i18n.t('bin.actual_bin_dimensions')
    actualDimensionsTable.tablePresentationStyle = adsk.core.TablePresentationStyles.transparentBackgroundTablePresentationStyle
    actualDimensionsTable.hasGrid = False
    actualDimensionsTable.minimumVisibleRows = len(rows)
    actualDimensionsTable.maximumVisibleRows = len(rows)
    return actualDimensionsTable

def compartmentCellSize() -> tuple[float, float, float]:
    """Width and length of a compartment grid cell in mm, and the smallest one that still fits the corner fillets"""
    wallThickness: float = commandUIState.getState(BIN_WALL_THICKNESS_INPUT_ID)
    xyClearance: float = commandUIState.getState(BIN_XY_CLEARANCE_INPUT_ID)
    def cell(baseUnit: float, binSize: int, cells: int) -> float:
        return round((baseUnit * binSize - wallThickness * 2 - xyClearance * 2 - wallThickness * (cells - 1)) / cells * 10, 2)
    return (
        cell(commandUIState.getState(BIN_BASE_WIDTH_UNIT_INPUT_ID), commandUIState.getState(BIN_WIDTH_INPUT_ID), commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID)),
        cell(commandUIState.getState(BIN_BASE_LENGTH_UNIT_INPUT_ID), commandUIState.getState(BIN_LENGTH_INPUT_ID), commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID)),
        round((const.BIN_CORNER_FILLET_RADIUS - wallThickness) * 2 * 10, 2),
    )

def millimeters(value: float) -> str:
    """A length in cm as mm, to the micron an untrimmed lip needs, without trailing zeros"""
    return f'{value * 10:.3f}'.rstrip('0').rstrip('.')

def isDocumentInInches() -> bool:
    return app.activeProduct.unitsManager.defaultLengthUnits == 'in'

def inches(value: float) -> str:
    """A length in cm in inches, as Fusion shows them"""
    return app.activeProduct.unitsManager.formatInternalValue(value, 'in', True)

def update_actual_bin_dimensions():
    global actualDimensionsTableUiState
    try:
        clearance = commandUIState.getState(BIN_XY_CLEARANCE_INPUT_ID)
        actualWidth = commandUIState.getState(BIN_BASE_WIDTH_UNIT_INPUT_ID) * commandUIState.getState(BIN_WIDTH_INPUT_ID) - clearance * 2
        actualLength = commandUIState.getState(BIN_BASE_LENGTH_UNIT_INPUT_ID) * commandUIState.getState(BIN_LENGTH_INPUT_ID) - clearance * 2
        lip = lipHeight(commandUIState.getState(BIN_LIP_TOP_TRIMMED_INPUT_ID), clearance) if commandUIState.getState(BIN_WITH_LIP_INPUT_ID) else 0
        actualHeight = commandUIState.getState(BIN_HEIGHT_UNIT_INPUT_ID) * commandUIState.getState(BIN_HEIGHT_INPUT_ID) + lip
        for (inputId, inchesId, label, tooltip, value) in [
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH, BIN_REAL_DIMENSIONS_TABLE_TOTAL_WIDTH_INCHES, 'Width: {value}mm', 'Total bin width: {value}', actualWidth),
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH, BIN_REAL_DIMENSIONS_TABLE_TOTAL_LENGTH_INCHES, 'Length: {value}mm', 'Total bin length: {value}', actualLength),
            (BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT, BIN_REAL_DIMENSIONS_TABLE_TOTAL_HEIGHT_INCHES, 'Height: {value}mm', 'Total bin height: {value}', actualHeight),
        ]:
            actualDimensionsTableUiState.updateValue(inputId, i18n.value(label, value=millimeters(value)))
            actualDimensionsTableUiState.getInput(inputId).tooltip = i18n.value(tooltip, value=f'{millimeters(value)}mm')
            if isDocumentInInches():
                actualDimensionsTableUiState.updateValue(inchesId, inches(value))
                actualDimensionsTableUiState.getInput(inchesId).tooltip = i18n.value(tooltip, value=inches(value))
    except:
        showErrorInMessageBox()

def addIconItems(dropdown: adsk.core.DropDownCommandInput, firstItems: list[str], selected: str):
    """Icons show their preview, separated by type"""
    for name in firstItems:
        dropdown.listItems.add(i18n.item(name), name == selected)
    for group in labelGenerator.listIconGroups():
        dropdown.listItems.addSeparator(-1)
        for icon in group:
            dropdown.listItems.add(i18n.item(icon.name), icon.name == selected, icon.previewFolder)
    if dropdown.selectedItem is None:
        dropdown.listItems.item(0).isSelected = True

def fullCompartmentDepth() -> float:
    """Depth of a full depth compartment from the bin top in mm, as the generator builds it"""
    heightUnit: float = commandUIState.getState(BIN_HEIGHT_UNIT_INPUT_ID)
    binHeight: float = commandUIState.getState(BIN_HEIGHT_INPUT_ID)
    # see binBodyTopHeight
    bodyHeight = binHeight * heightUnit - const.BIN_BASE_HEIGHT if heightUnit >= const.BIN_BASE_HEIGHT else (binHeight - 1) * heightUnit
    return round((bodyHeight - const.BIN_COMPARTMENT_BOTTOM_THICKNESS) * 10, 2)

def normalizeCompartmentPockets():
    """Pockets fitted to the compartment grid, after it changes size"""
    global compartmentPockets
    compartmentPockets = compartmentLayout.normalizePockets(
        compartmentPockets,
        commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID),
        commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID),
    )

def hasSingleCompartment() -> bool:
    """Merged cells of a custom grid make one compartment"""
    return len(compartmentLayout.normalizePockets(
        compartmentPockets,
        commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID),
        commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID),
    )) == 1

def updateLipTypeItems():
    """The lip types the bin type can have, light straight only for solid bins, see lipTypes. A lip type the bin type
    can't have goes back to light"""
    lipTypeInput: adsk.core.DropDownCommandInput = commandUIState.getInput(BIN_LIP_TYPE_INPUT_ID)
    available = lipTypes(commandUIState.getState(BIN_TYPE_DROPDOWN_ID) == BIN_TYPE_SOLID)
    if commandUIState.getState(BIN_LIP_TYPE_INPUT_ID) not in available:
        commandUIState.setValue(BIN_LIP_TYPE_INPUT_ID, LIP_TYPE_LIGHT)
    if [i18n.key(lipTypeInput.listItems.item(i).name) for i in range(lipTypeInput.listItems.count)] != available:
        lipTypeInput.listItems.clear()
        for lipType in available:
            lipTypeInput.listItems.add(i18n.item(lipType), False, os.path.join(LIP_TYPE_ICON_FOLDER, lipType))
    commandUIState.updateInputFromState(lipTypeInput)

def updateTabHollowSidesInput(isTabEnabled: bool):
    """Side walls are only opened for a hollow tab of a single compartment, the option is cleared when it can't apply"""
    isEnabled = isTabEnabled and commandUIState.getState(BIN_TAB_HOLLOW_INPUT_ID) and hasSingleCompartment()
    commandUIState.getInput(BIN_TAB_HOLLOW_SIDES_INPUT_ID).isEnabled = isEnabled
    if not isEnabled:
        commandUIState.updateValue(BIN_TAB_HOLLOW_SIDES_INPUT_ID, False)

def compartmentIconOptions() -> list[dict]:
    """Label icons for the drawing, with the preview images the icon dropdowns show"""
    def option(name: str, group: str = '', previewFolder: str = '') -> dict:
        def image(fileName: str) -> str:
            path = os.path.join(previewFolder, fileName)
            return pathlib.Path(path).as_uri() if previewFolder and os.path.isfile(path) else ''
        return {'name': name, 'group': group, 'image': image('32x32.png'), 'imageDark': image('32x32-dark.png')}
    options = [option(compartmentLayout.DEFAULT_ICON), option(labelGenerator.LABEL_ICON_NONE)]
    for group in labelGenerator.listIconGroups():
        for icon in group:
            folder = os.path.dirname(icon.path)
            groupName = 'Other' if os.path.samefile(folder, labelGenerator.LABEL_ICONS_FOLDER) else os.path.basename(folder).capitalize()
            options.append(option(icon.name, groupName, icon.previewFolder))
    return options

def compartmentsDrawingData(browserId: str) -> dict:
    """Everything the compartments drawing shows, sizes in mm"""
    xyClearance: float = commandUIState.getState(BIN_XY_CLEARANCE_INPUT_ID)
    (cellWidth, cellLength, minCellSize) = compartmentCellSize()
    hasTab = commandUIState.getState(BIN_HAS_TAB_INPUT_ID) and commandUIState.getState(BIN_GENERATE_BODY_INPUT_ID) and commandUIState.getState(BIN_TYPE_DROPDOWN_ID) == BIN_TYPE_HOLLOW
    return {
        'page': COMPARTMENTS_PAGE_GRID if browserId == BIN_COMPARTMENTS_GRID_BROWSER_ID else COMPARTMENTS_PAGE_LAYOUT,
        'columns': commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID),
        'rows': commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID),
        'binWidth': round((commandUIState.getState(BIN_BASE_WIDTH_UNIT_INPUT_ID) * commandUIState.getState(BIN_WIDTH_INPUT_ID) - xyClearance * 2) * 10, 2),
        'binLength': round((commandUIState.getState(BIN_BASE_LENGTH_UNIT_INPUT_ID) * commandUIState.getState(BIN_LENGTH_INPUT_ID) - xyClearance * 2) * 10, 2),
        'cellWidth': cellWidth,
        'cellLength': cellLength,
        'minCellSize': minCellSize,
        'maxCells': GRID_CELLS_MAX,
        'fullDepth': fullCompartmentDepth(),
        'pockets': compartmentPockets,
        'hasTab': hasTab,
        'defaultLabel': commandUIState.getState(BIN_TAB_LABEL_TEXT_INPUT_ID),
        'defaultIcon': commandUIState.getState(BIN_TAB_LABEL_ICON_INPUT_ID),
        'icons': compartmentIconOptions(),
    }

def refreshCompartmentsDrawing(skipBrowserId: str = None):
    """Both compartment pages, but the one that is getting its answer already"""
    for browserId in [BIN_COMPARTMENTS_GRID_BROWSER_ID, BIN_COMPARTMENTS_BROWSER_ID]:
        if browserId != skipBrowserId:
            browserPages.sendUpdate(commandUIState.commandInputs.get(browserId), compartmentsDrawingData(browserId))

def isHalfGrid() -> bool:
    return commandUIState.getState(BIN_HALF_GRID_INPUT_ID)

def gridDivisions() -> int:
    return binBuilder.gridDivisions(getInputsState())

def feetSize() -> tuple[float, float]:
    return binBuilder.feetSize(getInputsState())

def feetGridSize() -> tuple[int, int]:
    return binBuilder.feetGridSize(getInputsState())

def outlineCellsPerFoot() -> int:
    return binBuilder.outlineCellsPerFoot(getInputsState())

def normalizeShapeCells():
    """Shape cells within the bin, every cell when the shape is first shown"""
    global binShapeCells
    (columns, rows) = feetGridSize()
    if not commandUIState.getState(BIN_SHAPE_CUSTOM_ID):
        binShapeCells = []
        return
    binShapeCells = binShape.normalizeShape(binShapeCells, columns, rows)
    if len(binShapeCells) == 0:
        binShapeCells = binShape.rectangle(columns, rows)

def shapeCells() -> list[tuple[int, int]]:
    return binBuilder.shapeCells(getInputsState())

def outlineCells() -> list[tuple[int, int]]:
    return binBuilder.outlineCells(getInputsState())

def isShaped() -> bool:
    return binBuilder.isShaped(getInputsState())

def shapeError() -> str | None:
    return binBuilder.shapeError(getInputsState())

def creaseLayout() -> list[tuple[wallCreases.WallSide, int]]:
    return binBuilder.creaseLayout(getInputsState())

def shapeDrawingData() -> dict:
    (columns, rows) = feetGridSize()
    return {
        'columns': columns,
        'rows': rows,
        # a half foot is drawn half as wide
        'columnSizes': [size for (_, size) in binGrid.footSpans(feetSize()[0])],
        'rowSizes': [size for (_, size) in binGrid.footSpans(feetSize()[1])],
        'cells': shapeCells(),
        'error': i18n.value(shapeError()) if shapeError() is not None else None,
        'note': i18n.value(SHAPE_NOTE) if isShaped() else '',
    }

def refreshShapeDrawing():
    browserPages.sendUpdate(commandUIState.commandInputs.get(BIN_SHAPE_BROWSER_ID), shapeDrawingData())

def is_all_input_valid(inputs: adsk.core.CommandInputs):
    result = True
    base_width_unit: adsk.core.ValueCommandInput = inputs.itemById(BIN_BASE_WIDTH_UNIT_INPUT_ID)
    base_length_unit: adsk.core.ValueCommandInput = inputs.itemById(BIN_BASE_LENGTH_UNIT_INPUT_ID)

    height_unit: adsk.core.ValueCommandInput = inputs.itemById(BIN_HEIGHT_UNIT_INPUT_ID)
    xy_tolerance: adsk.core.ValueCommandInput = inputs.itemById(BIN_XY_CLEARANCE_INPUT_ID)
    bin_width: adsk.core.ValueCommandInput = inputs.itemById(BIN_WIDTH_INPUT_ID)
    bin_length: adsk.core.ValueCommandInput = inputs.itemById(BIN_LENGTH_INPUT_ID)
    bin_height: adsk.core.ValueCommandInput = inputs.itemById(BIN_HEIGHT_INPUT_ID)
    bin_wall_thickness: adsk.core.ValueCommandInput = inputs.itemById(BIN_WALL_THICKNESS_INPUT_ID)
    bin_screw_holes: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_SCREW_HOLES_INPUT_ID)
    bin_magnet_cutouts: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_MAGNET_CUTOUTS_INPUT_ID)
    bin_generate_base: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_GENERATE_BASE_INPUT_ID)
    bin_generate_body: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_GENERATE_BODY_INPUT_ID)
    bin_screw_hole_diameter: adsk.core.ValueCommandInput = inputs.itemById(BIN_SCREW_DIAMETER_INPUT)
    bin_magnet_cutout_diameter: adsk.core.ValueCommandInput = inputs.itemById(BIN_MAGNET_DIAMETER_INPUT)
    bin_magnet_cutout_depth: adsk.core.ValueCommandInput = inputs.itemById(BIN_MAGNET_HEIGHT_INPUT)
    with_lip: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_WITH_LIP_INPUT_ID)
    with_lip_notches: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_WITH_LIP_NOTCHES_INPUT_ID)
    has_scoop: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_HAS_SCOOP_INPUT_ID)
    binScoopMaxRadius: adsk.core.ValueCommandInput = inputs.itemById(BIN_SCOOP_MAX_RADIUS_INPUT_ID)
    hasTabInput: adsk.core.BoolValueCommandInput = inputs.itemById(BIN_HAS_TAB_INPUT_ID)
    binTabLength: adsk.core.ValueCommandInput = inputs.itemById(BIN_TAB_LENGTH_INPUT_ID)
    binTabWidth: adsk.core.ValueCommandInput = inputs.itemById(BIN_TAB_WIDTH_INPUT_ID)
    binTabPosition: adsk.core.ValueCommandInput = inputs.itemById(BIN_TAB_POSITION_INPUT_ID)
    binTabAngle: adsk.core.ValueCommandInput = inputs.itemById(BIN_TAB_ANGLE_INPUT_ID)
    binTypeDropdownInput: adsk.core.DropDownCommandInput = inputs.itemById(BIN_TYPE_DROPDOWN_ID)

    result = result and base_width_unit.value > 1
    result = result and base_length_unit.value > 1
    result = result and height_unit.value > 0.5
    result = result and xy_tolerance.value >= 0.01 and xy_tolerance.value <= 0.05
    result = result and bin_width.value > 0 and binGrid.isHalfStep(bin_width.value)
    result = result and bin_length.value > 0 and binGrid.isHalfStep(bin_length.value)
    result = result and bin_height.value >= 1
    result = result and bin_wall_thickness.value >= 0.04 and bin_wall_thickness.value <= 0.5
    result = result and inputs.itemById(BIN_RECESS_DEPTH_INPUT_ID).value >= 0
    if bin_generate_base.value:
        result = result and (not bin_screw_holes.value or bin_screw_hole_diameter.value > 0.1) and (not bin_magnet_cutouts.value or bin_screw_hole_diameter.value < bin_magnet_cutout_diameter.value)
        result = result and bin_magnet_cutout_depth.value > 0

    result = result and shapeError() is None
    if inputs.itemById(BIN_CREASES_INPUT_ID).value:
        result = result and inputs.itemById(BIN_CREASE_DEPTH_INPUT_ID).value > 0
        result = result and inputs.itemById(BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID).value > 0

    if bin_generate_body.value and i18n.key(binTypeDropdownInput.selectedItem.name) == BIN_TYPE_HOLLOW:
        if has_scoop.value:
            result = result and binScoopMaxRadius.value > 0
        if hasTabInput.value:
            result = result and binTabLength.value > 0
            result = result and binTabWidth.value > 0
            result = result and binTabPosition.value >= 0
            result = result and binTabAngle.value >= math.radians(30) and binTabAngle.value <= math.radians(65)
            binTabTopAngle: adsk.core.ValueCommandInput = inputs.itemById(BIN_TAB_TOP_ANGLE_INPUT_ID)
            result = result and binTabTopAngle.value >= 0 and binTabTopAngle.value <= math.radians(45)

    return result

# Function that is called when a user clicks the corresponding button in the UI.
# This defines the contents of the command dialog and connects to the command related events.
def command_created(args: adsk.core.CommandCreatedEventArgs):
    # General logging for debug.
    futil.log(f'{CMD_NAME} Command Created Event')
    global commandUIState
    global actualDimensionsTableUiState

    args.command.setDialogInitialSize(450, 500)
    global rebuildBodyToken
    global pendingRebuildBody
    global dialogInfo
    global dialogWorkflow
    dialogWorkflow = WORKFLOW_REBUILD if pendingRebuildBody is not None else WORKFLOW_CLONE if pendingConfig is not None else WORKFLOW_NEW
    loadedConfigs.clear()
    rebuildBodyToken = pendingRebuildBody.entityToken if pendingRebuildBody is not None else None
    rebuildName = pendingRebuildBody.name if pendingRebuildBody is not None else None
    pendingRebuildBody = None
    applyPendingConfig()

    # https://help.autodesk.com/view/fusion360/ENU/?contextId=CommandInputs
    inputs = args.command.commandInputs
    # Create a value input field and set the default using 1 unit of the default length unit.
    defaultLengthUnits = app.activeProduct.unitsManager.defaultLengthUnits

    infoGroup = inputs.addGroupCommandInput(INFO_GROUP, i18n.t('common.info'))
    dialogInfo = infoText()
    if rebuildName is not None:
        dialogInfo = warningLine(i18n.t('bin.b_rebuilding_b_in_place', name=html.escape(rebuildName))) + dialogInfo
    addInfoPage(infoGroup.children, INFO_BROWSER)
    infoGroup.isExpanded = commandUIState.getState(INFO_GROUP)
    commandUIState.registerCommandInput(infoGroup)

    basicSizesGroup = inputs.addGroupCommandInput(BIN_BASIC_SIZES_GROUP, i18n.t('bin.basic_sizes'))
    basicSizesGroup.isExpanded = commandUIState.getState(BIN_BASIC_SIZES_GROUP)
    commandUIState.registerCommandInput(basicSizesGroup)
    baseWidthUnitInput = basicSizesGroup.children.addValueInput(BIN_BASE_WIDTH_UNIT_INPUT_ID, i18n.t('bin.base_width_unit_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_BASE_WIDTH_UNIT_INPUT_ID)))
    baseWidthUnitInput.minimumValue = const.BASE_UNIT_MIN
    baseWidthUnitInput.isMinimumInclusive = True
    commandUIState.registerCommandInput(baseWidthUnitInput)
    baseLengthUnitInput = basicSizesGroup.children.addValueInput(BIN_BASE_LENGTH_UNIT_INPUT_ID, i18n.t('bin.base_length_unit_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_BASE_LENGTH_UNIT_INPUT_ID)))
    baseLengthUnitInput.minimumValue = const.BASE_UNIT_MIN
    baseLengthUnitInput.isMinimumInclusive = True
    commandUIState.registerCommandInput(baseLengthUnitInput)
    binHeightUnitInput = basicSizesGroup.children.addValueInput(BIN_HEIGHT_UNIT_INPUT_ID, i18n.t('bin.bin_height_unit_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_HEIGHT_UNIT_INPUT_ID)))
    binHeightUnitInput.minimumValue = const.HEIGHT_UNIT_MIN
    binHeightUnitInput.isMinimumInclusive = True
    commandUIState.registerCommandInput(binHeightUnitInput)
    xyClearanceInput = basicSizesGroup.children.addValueInput(BIN_XY_CLEARANCE_INPUT_ID, i18n.t('common.bin_xy_clearance_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_XY_CLEARANCE_INPUT_ID)))
    xyClearanceInput.minimumValue = 0.01
    xyClearanceInput.isMinimumInclusive = True
    xyClearanceInput.maximumValue = 0.05
    xyClearanceInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(xyClearanceInput)

    binDimensionsGroup = inputs.addGroupCommandInput(BIN_DIMENSIONS_GROUP, i18n.t('common.main_dimensions'))
    binDimensionsGroup.tooltipDescription = i18n.t('bin.set_in_base_units')
    binDimensionsGroup.isExpanded = commandUIState.getState(BIN_DIMENSIONS_GROUP)
    commandUIState.registerCommandInput(binDimensionsGroup)
    binWidthInput = binDimensionsGroup.children.addFloatSpinnerCommandInput(BIN_WIDTH_INPUT_ID, i18n.t('bin.bin_width_x_u'), '', 0.5, 100, 0.5, commandUIState.getState(BIN_WIDTH_INPUT_ID))
    binWidthInput.tooltip = i18n.t('bin.in_whole_or_half_base')
    commandUIState.registerCommandInput(binWidthInput)
    binLengthInput = binDimensionsGroup.children.addFloatSpinnerCommandInput(BIN_LENGTH_INPUT_ID, i18n.t('bin.bin_length_y_u'), '', 0.5, 100, 0.5, commandUIState.getState(BIN_LENGTH_INPUT_ID))
    binLengthInput.tooltip = i18n.t('bin.in_whole_or_half_base')
    commandUIState.registerCommandInput(binLengthInput)
    halfGridInput = binDimensionsGroup.children.addBoolValueInput(BIN_HALF_GRID_INPUT_ID, i18n.t('bin.half_grid'), True, '', commandUIState.getState(BIN_HALF_GRID_INPUT_ID))
    halfGridInput.tooltip = i18n.t(('bin.puts_the_bin_on_half'))
    commandUIState.registerCommandInput(halfGridInput)
    binHeightInput = binDimensionsGroup.children.addValueInput(BIN_HEIGHT_INPUT_ID, i18n.t('bin.bin_height_z_u'), '', adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_HEIGHT_INPUT_ID)))
    binHeightInput.minimumValue = 1
    binHeightInput.isMinimumInclusive = True
    commandUIState.registerCommandInput(binHeightInput)
    customShapeInput = binDimensionsGroup.children.addBoolValueInput(BIN_SHAPE_CUSTOM_ID, i18n.t('bin.custom_shape'), True, '', commandUIState.getState(BIN_SHAPE_CUSTOM_ID))
    customShapeInput.tooltip = i18n.t('bin.shows_a_drawing_of_the')
    commandUIState.registerCommandInput(customShapeInput)
    shapeBrowser = binDimensionsGroup.children.addBrowserCommandInput(BIN_SHAPE_BROWSER_ID, '', SHAPE_HTML_URL, 200, 200)
    shapeBrowser.isFullWidth = True
    shapeBrowser.isVisible = commandUIState.getState(BIN_SHAPE_CUSTOM_ID)
    commandUIState.registerCommandInput(shapeBrowser)
    placementInput = binDimensionsGroup.children.addDropDownCommandInput(BIN_PLACEMENT_INPUT_ID, i18n.t('bin.placement'), adsk.core.DropDownStyles.TextListDropDownStyle)
    placementInput.tooltip = i18n.t('bin.snaps_the_bin_to_the')
    for option in binBuilder.PLACEMENT_OPTIONS:
        placementInput.listItems.add(i18n.item(option), option == commandUIState.getState(BIN_PLACEMENT_INPUT_ID))
    commandUIState.registerCommandInput(placementInput)

    render_actual_bin_dimensions_table(binDimensionsGroup.children)

    binFeaturesGroup = inputs.addGroupCommandInput(BIN_FEATURES_GROUP, i18n.t('bin.bin_features'))
    binFeaturesGroup.isExpanded = commandUIState.getState(BIN_FEATURES_GROUP)
    commandUIState.registerCommandInput(binFeaturesGroup)
    generateBodyCheckboxInput = binFeaturesGroup.children.addBoolValueInput(BIN_GENERATE_BODY_INPUT_ID, i18n.t('bin.generate_body'), True, '', commandUIState.getState(BIN_GENERATE_BODY_INPUT_ID))
    commandUIState.registerCommandInput(generateBodyCheckboxInput)
    binTypeDropdown = binFeaturesGroup.children.addDropDownCommandInput(BIN_TYPE_DROPDOWN_ID, i18n.t('bin.bin_type'), adsk.core.DropDownStyles.LabeledIconDropDownStyle)
    binTypeDropdownDefaultValue = commandUIState.getState(BIN_TYPE_DROPDOWN_ID)
    binTypeDropdown.listItems.add(i18n.item(BIN_TYPE_HOLLOW), binTypeDropdownDefaultValue == BIN_TYPE_HOLLOW)
    binTypeDropdown.listItems.add(i18n.item(BIN_TYPE_SHELLED), binTypeDropdownDefaultValue == BIN_TYPE_SHELLED)
    binTypeDropdown.listItems.add(i18n.item(BIN_TYPE_SOLID), binTypeDropdownDefaultValue == BIN_TYPE_SOLID)
    commandUIState.registerCommandInput(binTypeDropdown)

    binWallThicknessInput = binFeaturesGroup.children.addValueInput(BIN_WALL_THICKNESS_INPUT_ID, i18n.t('bin.bin_wall_thickness'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_WALL_THICKNESS_INPUT_ID)))
    binWallThicknessInput.minimumValue = 0.04
    binWallThicknessInput.isMinimumInclusive = True
    binWallThicknessInput.maximumValue = 0.5
    binWallThicknessInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(binWallThicknessInput)
    recessDepthInput = binFeaturesGroup.children.addValueInput(BIN_RECESS_DEPTH_INPUT_ID, i18n.t('bin.recess_depth'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_RECESS_DEPTH_INPUT_ID)))
    recessDepthInput.minimumValue = 0
    recessDepthInput.isMinimumInclusive = True
    recessDepthInput.tooltip = i18n.t('bin.recess_depth_tooltip')
    commandUIState.registerCommandInput(recessDepthInput)
    generateLipCheckboxInput = binFeaturesGroup.children.addBoolValueInput(BIN_WITH_LIP_INPUT_ID, i18n.t('bin.generate_lip_for_stackability'), True, '', commandUIState.getState(BIN_WITH_LIP_INPUT_ID))
    commandUIState.registerCommandInput(generateLipCheckboxInput)
    hasLipNotches = binFeaturesGroup.children.addBoolValueInput(BIN_WITH_LIP_NOTCHES_INPUT_ID, i18n.t('bin.generate_lip_notches'), True, '', commandUIState.getState(BIN_WITH_LIP_NOTCHES_INPUT_ID))
    hasLipNotches.isEnabled = commandUIState.getState(BIN_WITH_LIP_INPUT_ID)
    commandUIState.registerCommandInput(hasLipNotches)
    lipTypeInput = binFeaturesGroup.children.addDropDownCommandInput(BIN_LIP_TYPE_INPUT_ID, i18n.t('bin.lip_type'), adsk.core.DropDownStyles.LabeledIconDropDownStyle)
    lipTypeInput.tooltip = i18n.t('bin.light_keeps_the_inside_of')
    commandUIState.registerCommandInput(lipTypeInput)
    updateLipTypeItems()
    lipTopTrimmedInput = binFeaturesGroup.children.addBoolValueInput(BIN_LIP_TOP_TRIMMED_INPUT_ID, i18n.t('bin.trim_lip_top'), True, '', commandUIState.getState(BIN_LIP_TOP_TRIMMED_INPUT_ID))
    lipTopTrimmedInput.tooltip = i18n.t('bin.cuts_the_top_of_the')
    commandUIState.registerCommandInput(lipTopTrimmedInput)
    creasesInput = binFeaturesGroup.children.addBoolValueInput(BIN_CREASES_INPUT_ID, i18n.t('bin.fold_long_walls_for_stiffness'), True, '', commandUIState.getState(BIN_CREASES_INPUT_ID))
    creasesInput.tooltip = i18n.t(('bin.folds_walls_of_hollow_and'))
    commandUIState.registerCommandInput(creasesInput)
    for (inputId, label, units, minimum) in [
        (BIN_CREASE_DEPTH_INPUT_ID, 'Crease depth', defaultLengthUnits, 0.05),
        (BIN_CREASE_MIN_LENGTH_INPUT_ID, 'Creased wall min length (u)', '', 1),
        (BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID, 'Crease panel max length (u)', '', 1),
        (BIN_CREASE_MIN_HEIGHT_INPUT_ID, 'Creased bin min height (u)', '', 1),
    ]:
        creaseValueInput = binFeaturesGroup.children.addValueInput(inputId, i18n.value(label), units, adsk.core.ValueInput.createByReal(commandUIState.getState(inputId)))
        creaseValueInput.minimumValue = minimum
        creaseValueInput.isMinimumInclusive = True
        commandUIState.registerCommandInput(creaseValueInput)

    compartmentsGroup: adsk.core.GroupCommandInput = inputs.addGroupCommandInput(BIN_COMPARTMENTS_GROUP_ID, i18n.t('bin.bin_compartments'))
    compartmentsGroup.isExpanded = commandUIState.getState(BIN_COMPARTMENTS_GROUP_ID)
    commandUIState.registerCommandInput(compartmentsGroup)
    compartmentsGridBrowser = compartmentsGroup.children.addBrowserCommandInput(BIN_COMPARTMENTS_GRID_BROWSER_ID, '', COMPARTMENTS_HTML_URL, 30, 30)
    compartmentsGridBrowser.isFullWidth = True
    commandUIState.registerCommandInput(compartmentsGridBrowser)
    showLayoutInput = compartmentsGroup.children.addBoolValueInput(BIN_COMPARTMENTS_SHOW_LAYOUT_ID, i18n.t('bin.edit_compartment_layout'), True, '', commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID))
    showLayoutInput.tooltip = i18n.t('bin.shows_a_drawing_of_the_2')
    commandUIState.registerCommandInput(showLayoutInput)
    compartmentsBrowser = compartmentsGroup.children.addBrowserCommandInput(BIN_COMPARTMENTS_BROWSER_ID, '', COMPARTMENTS_HTML_URL, 270, 270)
    compartmentsBrowser.isFullWidth = True
    compartmentsBrowser.isVisible = commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID)
    commandUIState.registerCommandInput(compartmentsBrowser)

    binScoopGroup = compartmentsGroup.children.addGroupCommandInput(BIN_SCOOP_GROUP_ID, i18n.t('bin.scoop'))
    binScoopGroup.isExpanded = commandUIState.getState(BIN_SCOOP_GROUP_ID)
    commandUIState.registerCommandInput(binScoopGroup)
    generateScoopCheckboxInput = binScoopGroup.children.addBoolValueInput(BIN_HAS_SCOOP_INPUT_ID, i18n.t('bin.add_scoop_along_bin_width'), True, '', commandUIState.getState(BIN_HAS_SCOOP_INPUT_ID))
    commandUIState.registerCommandInput(generateScoopCheckboxInput)
    binScoopMaxRadiusInput = binScoopGroup.children.addValueInput(BIN_SCOOP_MAX_RADIUS_INPUT_ID, i18n.t('bin.scoop_max_radius_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_SCOOP_MAX_RADIUS_INPUT_ID)))
    commandUIState.registerCommandInput(binScoopMaxRadiusInput)
    for input in binScoopGroup.children:
        if not input.id == BIN_HAS_SCOOP_INPUT_ID:
            input.isEnabled = commandUIState.getState(BIN_HAS_SCOOP_INPUT_ID)

    binTabFeaturesGroup = compartmentsGroup.children.addGroupCommandInput(BIN_TAB_FEATURES_GROUP_ID, i18n.t('bin.label_tab'))
    binTabFeaturesGroup.isExpanded = commandUIState.getState(BIN_TAB_FEATURES_GROUP_ID)
    commandUIState.registerCommandInput(binTabFeaturesGroup)
    generateTabCheckboxinput = binTabFeaturesGroup.children.addBoolValueInput(BIN_HAS_TAB_INPUT_ID, i18n.t('bin.add_label_tab_along_bin'), True, '', commandUIState.getState(BIN_HAS_TAB_INPUT_ID))
    commandUIState.registerCommandInput(generateTabCheckboxinput)
    binTabLengthInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_LENGTH_INPUT_ID, i18n.t('bin.tab_length_u'), '', adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_TAB_LENGTH_INPUT_ID)))
    commandUIState.registerCommandInput(binTabLengthInput)
    binTabWidthInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_WIDTH_INPUT_ID, i18n.t('bin.tab_width_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_TAB_WIDTH_INPUT_ID)))
    commandUIState.registerCommandInput(binTabWidthInput)
    binTabPostionInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_POSITION_INPUT_ID, i18n.t('bin.tab_offset_u'), '', adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_TAB_POSITION_INPUT_ID)))
    commandUIState.registerCommandInput(binTabPostionInput)
    tabObverhangAngleInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_ANGLE_INPUT_ID, i18n.t('bin.tab_overhang_angle'), 'deg', adsk.core.ValueInput.createByString(str(commandUIState.getState(BIN_TAB_ANGLE_INPUT_ID))))
    tabObverhangAngleInput.minimumValue = math.radians(30)
    tabObverhangAngleInput.isMinimumInclusive = True
    tabObverhangAngleInput.maximumValue = math.radians(65)
    tabObverhangAngleInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(tabObverhangAngleInput)
    tabTopAngleInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_TOP_ANGLE_INPUT_ID, i18n.t('bin.tab_top_angle'), 'deg', adsk.core.ValueInput.createByString(str(commandUIState.getState(BIN_TAB_TOP_ANGLE_INPUT_ID))))
    tabTopAngleInput.tooltip = i18n.t('bin.tilts_the_tab_top_down')
    tabTopAngleInput.minimumValue = 0
    tabTopAngleInput.isMinimumInclusive = True
    tabTopAngleInput.maximumValue = math.radians(45)
    tabTopAngleInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(tabTopAngleInput)
    tabTopOffsetInput = binTabFeaturesGroup.children.addValueInput(BIN_TAB_TOP_OFFSET_INPUT_ID, i18n.t('bin.tab_top_offset_mm'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_TAB_TOP_OFFSET_INPUT_ID)))
    tabTopOffsetInput.tooltip = i18n.t('bin.how_far_the_tab_is')
    tabTopOffsetInput.minimumValue = 0
    tabTopOffsetInput.isMinimumInclusive = True
    tabTopOffsetInput.maximumValue = 0.2
    tabTopOffsetInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(tabTopOffsetInput)
    tabHollowInput = binTabFeaturesGroup.children.addBoolValueInput(BIN_TAB_HOLLOW_INPUT_ID, i18n.t('bin.hollow_tab'), True, '', commandUIState.getState(BIN_TAB_HOLLOW_INPUT_ID))
    tabHollowInput.tooltip = i18n.t('bin.shells_the_tab_with_the')
    commandUIState.registerCommandInput(tabHollowInput)
    tabHollowSidesInput = binTabFeaturesGroup.children.addBoolValueInput(BIN_TAB_HOLLOW_SIDES_INPUT_ID, i18n.t('bin.open_through_side_walls'), True, '', commandUIState.getState(BIN_TAB_HOLLOW_SIDES_INPUT_ID))
    tabHollowSidesInput.tooltip = i18n.t('bin.also_opens_a_hollow_tab')
    commandUIState.registerCommandInput(tabHollowSidesInput)
    labelTextInput = binTabFeaturesGroup.children.addStringValueInput(BIN_TAB_LABEL_TEXT_INPUT_ID, i18n.t('bin.label_text'), commandUIState.getState(BIN_TAB_LABEL_TEXT_INPUT_ID))
    labelTextInput.tooltip = i18n.t('bin.text_on_every_compartment_label')
    commandUIState.registerCommandInput(labelTextInput)
    labelIconInput = binTabFeaturesGroup.children.addDropDownCommandInput(BIN_TAB_LABEL_ICON_INPUT_ID, i18n.t('bin.label_icon'), adsk.core.DropDownStyles.LabeledIconDropDownStyle)
    addIconItems(labelIconInput, [labelGenerator.LABEL_ICON_NONE], commandUIState.getState(BIN_TAB_LABEL_ICON_INPUT_ID))
    commandUIState.registerCommandInput(labelIconInput)
    labelStyleInput = binTabFeaturesGroup.children.addDropDownCommandInput(BIN_TAB_LABEL_STYLE_INPUT_ID, i18n.t('bin.label_style'), adsk.core.DropDownStyles.TextListDropDownStyle)
    labelStyleInput.tooltip = i18n.t('bin.outline_splits_the_tab_face')
    for style in labelGenerator.LABEL_STYLES:
        labelStyleInput.listItems.add(i18n.item(style), style == commandUIState.getState(BIN_TAB_LABEL_STYLE_INPUT_ID))
    commandUIState.registerCommandInput(labelStyleInput)
    labelBoldInput = binTabFeaturesGroup.children.addBoolValueInput(BIN_TAB_LABEL_BOLD_INPUT_ID, i18n.t('bin.bold_label_text'), True, '', commandUIState.getState(BIN_TAB_LABEL_BOLD_INPUT_ID))
    commandUIState.registerCommandInput(labelBoldInput)
    for input in binTabFeaturesGroup.children:
        if not input.id == BIN_HAS_TAB_INPUT_ID:
            input.isEnabled = commandUIState.getState(BIN_HAS_TAB_INPUT_ID)
    updateTabHollowSidesInput(commandUIState.getState(BIN_HAS_TAB_INPUT_ID))

    baseFeaturesGroup = inputs.addGroupCommandInput(BIN_BASE_FEATURES_GROUP_ID, i18n.t('bin.base_interface_features'))
    baseFeaturesGroup.isExpanded = commandUIState.getState(BIN_BASE_FEATURES_GROUP_ID)
    commandUIState.registerCommandInput(baseFeaturesGroup)
    generateBaseCheckboxInput = baseFeaturesGroup.children.addBoolValueInput(BIN_GENERATE_BASE_INPUT_ID, i18n.t('bin.generate_base'), True, '', commandUIState.getState(BIN_GENERATE_BASE_INPUT_ID))
    commandUIState.registerCommandInput(generateBaseCheckboxInput)
    jointOriginsCheckboxInput = baseFeaturesGroup.children.addBoolValueInput(BIN_JOINT_ORIGINS_INPUT_ID, i18n.t('common.add_joint_origins'), True, '', commandUIState.getState(BIN_JOINT_ORIGINS_INPUT_ID))
    jointOriginsCheckboxInput.tooltip = i18n.t('bin.a_joint_origin_at_the')
    commandUIState.registerCommandInput(jointOriginsCheckboxInput)
    generateScrewHolesCheckboxInput = baseFeaturesGroup.children.addBoolValueInput(BIN_SCREW_HOLES_INPUT_ID, i18n.t('common.add_screw_holes'), True, '', commandUIState.getState(BIN_SCREW_HOLES_INPUT_ID))
    commandUIState.registerCommandInput(generateScrewHolesCheckboxInput)
    screwSizeInput = baseFeaturesGroup.children.addValueInput(BIN_SCREW_DIAMETER_INPUT, i18n.t('common.screw_hole_diameter'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_SCREW_DIAMETER_INPUT)))
    screwSizeInput.minimumValue = 0.1
    screwSizeInput.isMinimumInclusive = True
    screwSizeInput.maximumValue = 1
    screwSizeInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(screwSizeInput)
    generateMagnetSocketCheckboxInput = baseFeaturesGroup.children.addBoolValueInput(BIN_MAGNET_CUTOUTS_INPUT_ID, i18n.t('bin.add_magnet_sockets'), True, '', commandUIState.getState(BIN_MAGNET_CUTOUTS_INPUT_ID))
    commandUIState.registerCommandInput(generateMagnetSocketCheckboxInput)
    generateMagnetsTabCheckboxInput = baseFeaturesGroup.children.addBoolValueInput(BIN_MAGNET_CUTOUTS_TABS_INPUT_ID, i18n.t('bin.add_tabs_to_magnet_sockets'), True, '', commandUIState.getState(BIN_MAGNET_CUTOUTS_TABS_INPUT_ID))
    commandUIState.registerCommandInput(generateMagnetsTabCheckboxInput)
    magnetSizeInput = baseFeaturesGroup.children.addValueInput(BIN_MAGNET_DIAMETER_INPUT, i18n.t('common.magnet_cutout_diameter'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_MAGNET_DIAMETER_INPUT)))
    magnetSizeInput.minimumValue = 0.1
    magnetSizeInput.isMinimumInclusive = True
    magnetSizeInput.maximumValue = 1
    magnetSizeInput.isMaximumInclusive = True
    commandUIState.registerCommandInput(magnetSizeInput)
    magnetHeightInput = baseFeaturesGroup.children.addValueInput(BIN_MAGNET_HEIGHT_INPUT, i18n.t('common.magnet_cutout_depth'), defaultLengthUnits, adsk.core.ValueInput.createByReal(commandUIState.getState(BIN_MAGNET_HEIGHT_INPUT)))
    magnetHeightInput.minimumValue = 0.1
    magnetHeightInput.isMinimumInclusive = True
    commandUIState.registerCommandInput(magnetHeightInput)

    userChangesGroup = inputs.addGroupCommandInput(USER_CHANGES_GROUP_ID, i18n.t('bin.changes'))
    userChangesGroup.isExpanded = commandUIState.getState(USER_CHANGES_GROUP_ID)
    commandUIState.registerCommandInput(userChangesGroup)
    addDefaultsButtonRow(userChangesGroup.children, INPUT_CHANGES_BUTTONS_BROWSER)
    addButtonRow(userChangesGroup.children, CONFIG_BUTTONS_BROWSER)

    previewGroup = inputs.addGroupCommandInput(PREVIEW_GROUP_ID, i18n.t('common.preview'))
    previewGroup.isExpanded = commandUIState.getState(PREVIEW_GROUP_ID)
    commandUIState.registerCommandInput(userChangesGroup)
    showPreviewCheckboxInput =  previewGroup.children.addBoolValueInput(SHOW_PREVIEW_INPUT, i18n.t('bin.show_auto_update_preview_slow'), True, '', False)
    commandUIState.registerCommandInput(showPreviewCheckboxInput)
    showPreviewManual = previewGroup.children.addBoolValueInput(SHOW_PREVIEW_MANUAL_INPUT, i18n.t('bin.update_preview_once'), False, '', False)
    showPreviewManual.isFullWidth = True
    commandUIState.registerCommandInput(showPreviewManual)
    # not registered with the dialog state, it's neither remembered nor part of the generated settings
    previewGroup.children.addTextBoxCommandInput(PREVIEW_TIME_INPUT, i18n.t('common.last_preview'), i18n.t('common.none_yet'), 1, True)

    refreshUi()

    futil.add_handler(args.command.execute, command_execute, local_handlers=local_handlers)
    futil.add_handler(args.command.inputChanged, command_input_changed, local_handlers=local_handlers)
    futil.add_handler(args.command.executePreview, command_preview, local_handlers=local_handlers)
    futil.add_handler(args.command.validateInputs, command_validate_input, local_handlers=local_handlers)
    futil.add_handler(args.command.destroy, command_destroy, local_handlers=local_handlers)
    futil.add_handler(args.command.incomingFromHTML, command_incoming_from_html, local_handlers=local_handlers)


# This event handler is called when the user clicks the OK button in the command dialog or
# is immediately called after the created event not command inputs were created for the dialog.
def command_execute(args: adsk.core.CommandEventArgs):
    futil.log(f'{CMD_NAME} Command Execute Event')
    generateBin(args, False)

# This event handler is called when the command needs to compute a new preview in the graphics window.
def command_preview(args: adsk.core.CommandEventArgs):
    futil.log(f'{CMD_NAME} Command Preview Event')
    inputs = args.command.commandInputs
    if is_all_input_valid(inputs):
        showPreview: adsk.core.BoolValueCommandInput = inputs.itemById(SHOW_PREVIEW_INPUT)
        showPreviewManual: adsk.core.BoolValueCommandInput = inputs.itemById(SHOW_PREVIEW_MANUAL_INPUT)
        if showPreview.value or showPreviewManual.value:
            startTime = time.perf_counter()
            isBuilt = generateBin(args, True)
            # OK keeps a valid preview instead of building again, a rebuild's preview is only a look at the new bin
            args.isValidResult = isBuilt and rebuildBodyToken is None
            showPreviewTime(inputs, time.perf_counter() - startTime, isBuilt)
            showPreviewManual.value = False
            commandUIState.onInputUpdate(showPreviewManual)
    else:
        args.executeFailed = True
        args.executeFailedMessage = i18n.t('common.some_inputs_are_invalid_unable')

def showPreviewTime(inputs: adsk.core.CommandInputs, seconds: float, isValid: bool):
    inputs.itemById(PREVIEW_TIME_INPUT).text = f'{seconds:.2f} s' if isValid else i18n.t('common.failed_after_s', seconds=f'{seconds:.2f}')

def command_input_changed(args: adsk.core.InputChangedEventArgs):
    changed_input = args.input
    inputs = args.inputs
    global commandUIState
    global compartmentPockets
    global binShapeCells
    futil.log(f'{CMD_NAME} Input Changed Event fired from a change to {changed_input.id}')
    # the preview time is only shown, nothing follows from it
    if changed_input.id == PREVIEW_TIME_INPUT:
        return
    commandUIState.onInputUpdate(changed_input)
    if changed_input.id == BIN_TYPE_DROPDOWN_ID:
        commandUIState.updateValue(BIN_TAB_HOLLOW_INPUT_ID, commandUIState.getState(BIN_TYPE_DROPDOWN_ID) == BIN_TYPE_SHELLED)
    elif changed_input.id == BIN_COMPARTMENTS_SHOW_LAYOUT_ID and not commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID):
        # back to the uniform grid, refreshUi fills it with single cells
        compartmentPockets = []
    elif changed_input.id == BIN_HALF_GRID_INPUT_ID:
        # the drawn shape keeps its footprint in the cells of the other grid
        binShapeCells = binShape.splitCells(binShapeCells) if isHalfGrid() else binShape.mergeCells(binShapeCells)
    refreshUi()

    if isinstance(changed_input, adsk.core.GroupCommandInput) and changed_input.isExpanded == True:
        for input in changed_input.children:
            commandUIState.registerCommandInput(input)
        refreshUi()


# This event handler is called when the user interacts with any of the inputs in the dialog
# which allows you to verify that all of the inputs are valid and enables the OK button.
def command_validate_input(args: adsk.core.ValidateInputsEventArgs):
    # General logging for debug.
    futil.log(f'{CMD_NAME} Validate Input Event')

    inputs = args.inputs

    # Verify the validity of the input values. This controls if the OK button is enabled or not.
    args.areInputsValid = is_all_input_valid(inputs)
    futil.log(f'{CMD_NAME} Inputs are {"valid" if args.areInputsValid else "invalid"}')


# This event handler is called when the compartments drawing asks for its data once loaded or changes the pockets.
def command_incoming_from_html(args: adsk.core.HTMLEventArgs):
    browserPages.handleMessage(args, pageHandlers(args.browserCommandInput.id, args.browserCommandInput.parentCommand))

def pageHandlers(browserId: str, command: adsk.core.Command) -> dict[str, browserPages.Handler]:
    """What the pages of the dialog send, see browserPages.handleMessage"""
    def preview():
        if commandUIState.getInput(SHOW_PREVIEW_INPUT).value:
            command.doExecutePreview()

    def onDefaults(action: str):
        if action == DEFAULTS_SAVE:
            saveUIInputsAsDefaults()
            return
        if action == DEFAULTS_FACTORY_RESET:
            configUtils.deleteConfigFile(UI_INPUT_DEFAULTS_CONFIG_PATH)
        initDefaultUiState()
        refreshUi()
        preview()

    def onShape(cells):
        global binShapeCells
        binShapeCells = cells
        normalizeShapeCells()
        # scoop, tab and compartments inputs depend on the shape
        onChangeValidate()
        preview()
        # the page redraws from the answer, with the error of the shape it sent
        return shapeDrawingData()

    def onPockets(pockets):
        global compartmentPockets
        compartmentPockets = pockets
        normalizeCompartmentPockets()
        # merging cells changes how many compartments there are, which some inputs depend on
        onChangeValidate()
        preview()

    def onGrid(grid):
        try:
            for (inputId, key) in [(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID, 'columns'), (BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID, 'rows')]:
                commandUIState.updateValue(inputId, max(1, min(GRID_CELLS_MAX, int(grid[key]))))
        except (ValueError, TypeError, KeyError) as err:
            futil.log(f'{CMD_NAME} Ignoring grid size from the drawing, {err}')
        normalizeCompartmentPockets()
        onChangeValidate()
        # the page that changed it redraws from the answer
        refreshCompartmentsDrawing(browserId)
        preview()
        return compartmentsDrawingData(browserId)

    def onLoadConfig(text: str, fileName: str):
        state = readConfig(text, i18n.t('common.loaded', fileName=fileName))
        if state is None:
            return
        loadedConfigs.append(fileName)
        applyInputsState(state)
        refreshUi()
        preview()

    if browserId == INFO_BROWSER:
        return infoPageHandlers(dialogInfo, command.commandInputs.itemById(INFO_BROWSER))
    if browserId == INPUT_CHANGES_BUTTONS_BROWSER:
        return defaultsButtonsHandlers(onDefaults)
    if browserId == CONFIG_BUTTONS_BROWSER:
        return configButtons.configButtonsHandlers(
            'bin',
            lambda: configJson.configText(configJson.GENERATOR_BIN, configJson.stateToJson(configJson.GENERATOR_BIN, getInputsState()), tagUtils.getGeneratorVersion()),
            lambda: binBuilder.binDisplayName(getInputsState()),
            onLoad=onLoadConfig,
        )
    if browserId == BIN_SHAPE_BROWSER_ID:
        return {browserPages.READY: lambda _: shapeDrawingData(), 'shape': onShape}
    return {browserPages.READY: lambda _: compartmentsDrawingData(browserId), 'pockets': onPockets, 'grid': onGrid}

# This event handler is called when the command terminates.
def command_destroy(args: adsk.core.CommandEventArgs):
    # General logging for debug.
    futil.log(f'{CMD_NAME} Command Destroy Event "{args.terminationReason}"')
    global local_handlers
    global rebuildBodyToken
    local_handlers = []
    rebuildBodyToken = None
    if args.terminationReason == adsk.core.CommandTerminationReason.CompletedTerminationReason:
        # once the command is over, so the selection stays
        selection.showBuiltBodies(builtBodies)
        if len(rebuildNotes) > 0:
            ui.messageBox(
                i18n.t('bin.the_bin_was_rebuilt_these') + '\n'.join(rebuildNotes),
                i18n.value(CMD_NAME),
                adsk.core.MessageBoxButtonTypes.OKButtonType,
                adsk.core.MessageBoxIconTypes.WarningIconType,
            )

def onChangeValidate():
    global commandUIState

    generateBase: bool = commandUIState.getState(BIN_GENERATE_BASE_INPUT_ID)
    commandUIState.getInput(BIN_JOINT_ORIGINS_INPUT_ID).isEnabled = generateBase
    # half feet have no room for holes
    hasHoles = generateBase and not isHalfGrid()
    for inputId in [BIN_SCREW_HOLES_INPUT_ID, BIN_MAGNET_CUTOUTS_INPUT_ID, BIN_MAGNET_CUTOUTS_TABS_INPUT_ID, BIN_MAGNET_DIAMETER_INPUT, BIN_MAGNET_HEIGHT_INPUT, BIN_SCREW_DIAMETER_INPUT]:
        commandUIState.getInput(inputId).isEnabled = hasHoles

    generateBody: bool = commandUIState.getState(BIN_GENERATE_BODY_INPUT_ID)
    binType: str = commandUIState.getState(BIN_TYPE_DROPDOWN_ID)
    # scoop and tab only follow a rectangle so far
    shaped = isShaped()
    updateLipTypeItems()
    # a solid bin has walls around its recess, or where the chamfer under a light lip widens them into it
    hasLipChamfer = commandUIState.getState(BIN_WITH_LIP_INPUT_ID) and commandUIState.getState(BIN_LIP_TYPE_INPUT_ID) == LIP_TYPE_LIGHT
    hasRecess = commandUIState.getState(BIN_RECESS_DEPTH_INPUT_ID) > 0
    commandUIState.getInput(BIN_WALL_THICKNESS_INPUT_ID).isEnabled = generateBody and (binType != BIN_TYPE_SOLID or hasLipChamfer or hasRecess)
    commandUIState.getInput(BIN_RECESS_DEPTH_INPUT_ID).isEnabled = generateBody and binType == BIN_TYPE_SOLID
    commandUIState.getInput(BIN_WITH_LIP_INPUT_ID).isEnabled = generateBody
    commandUIState.getInput(BIN_WITH_LIP_NOTCHES_INPUT_ID).isEnabled = generateBody
    commandUIState.getInput(BIN_LIP_TYPE_INPUT_ID).isEnabled = generateBody
    commandUIState.getInput(BIN_LIP_TOP_TRIMMED_INPUT_ID).isEnabled = generateBody
    commandUIState.getInput(BIN_HAS_SCOOP_INPUT_ID).isEnabled = not shaped
    commandUIState.getInput(BIN_HAS_TAB_INPUT_ID).isEnabled = generateBody and not shaped
    generateTab: bool = commandUIState.getState(BIN_HAS_TAB_INPUT_ID)
    for input in commandUIState.getInput(BIN_TAB_FEATURES_GROUP_ID).children:
        if not input.id == BIN_HAS_TAB_INPUT_ID:
            input.isEnabled = generateBody and generateTab and not shaped
    creased = len(creaseLayout()) > 0
    if creased:
        # the folds would run into the hollow of the tab on the back wall
        commandUIState.getInput(BIN_TAB_HOLLOW_INPUT_ID).isEnabled = False
        commandUIState.updateValue(BIN_TAB_HOLLOW_INPUT_ID, False)
    updateTabHollowSidesInput(generateBody and generateTab and not shaped)

    generateLip: bool = commandUIState.getState(BIN_WITH_LIP_INPUT_ID)
    for inputId in [BIN_WITH_LIP_NOTCHES_INPUT_ID, BIN_LIP_TYPE_INPUT_ID, BIN_LIP_TOP_TRIMMED_INPUT_ID]:
        commandUIState.getInput(inputId).isEnabled = generateLip

    canCrease = generateBody and not binType == BIN_TYPE_SOLID
    commandUIState.getInput(BIN_CREASES_INPUT_ID).isEnabled = canCrease
    for inputId in [BIN_CREASE_DEPTH_INPUT_ID, BIN_CREASE_MIN_LENGTH_INPUT_ID, BIN_CREASE_MAX_PANEL_LENGTH_INPUT_ID, BIN_CREASE_MIN_HEIGHT_INPUT_ID]:
        commandUIState.getInput(inputId).isEnabled = canCrease and commandUIState.getState(BIN_CREASES_INPUT_ID)

    generateScoop: bool = commandUIState.getState(BIN_HAS_SCOOP_INPUT_ID)
    commandUIState.getInput(BIN_SCOOP_MAX_RADIUS_INPUT_ID).isEnabled = generateScoop and not shaped

    generateTab: bool = commandUIState.getState(BIN_HAS_TAB_INPUT_ID)
    commandUIState.getInput(BIN_TAB_LENGTH_INPUT_ID).isEnabled = generateTab and not shaped
    commandUIState.getInput(BIN_TAB_WIDTH_INPUT_ID).isEnabled = generateTab and not shaped
    commandUIState.getInput(BIN_TAB_ANGLE_INPUT_ID).isEnabled = generateTab and not shaped
    commandUIState.getInput(BIN_TAB_POSITION_INPUT_ID).isEnabled = generateTab and not shaped

    # shaped and creased bins have a single cavity, the compartments drawing is hidden but keeps its layout for later
    singleCavity = shaped or creased
    commandUIState.getInput(BIN_COMPARTMENTS_SHOW_LAYOUT_ID).isEnabled = not singleCavity
    commandUIState.getInput(BIN_COMPARTMENTS_GRID_BROWSER_ID).isVisible = not singleCavity
    commandUIState.getInput(BIN_COMPARTMENTS_BROWSER_ID).isVisible = commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID) and not singleCavity
    commandUIState.getInput(BIN_SHAPE_BROWSER_ID).isVisible = commandUIState.getState(BIN_SHAPE_CUSTOM_ID)

    showPreview: bool = commandUIState.getInput(SHOW_PREVIEW_INPUT).value
    commandUIState.getInput(SHOW_PREVIEW_MANUAL_INPUT).isVisible = not showPreview

def saveUIInputsAsDefaults():
    futil.log(f'{CMD_NAME} Saving UI state to file')
    result = configUtils.dumpJsonConfig(UI_INPUT_DEFAULTS_CONFIG_PATH, {
        'static_ui': commandUIState.toDict(ignoreKeys=[SHOW_PREVIEW_MANUAL_INPUT, SHOW_PREVIEW_INPUT]),
        'compartments': compartmentPockets,
        'shape': binShapeCells,
        })
    if result:
        futil.log(f'{CMD_NAME} Saved successfully')
    else:
        futil.log(f'{CMD_NAME} UI state failed to save')

def snapshotSettings(inputs: adsk.core.CommandInputs) -> list[dict]:
    settings = settingsUtils.snapshotInputs(
        inputs,
        [INFO_GROUP, USER_CHANGES_GROUP_ID, PREVIEW_GROUP_ID, BIN_REAL_DIMENSIONS_TABLE],
        CMD_NAME,
    )
    # the drawing isn't an input with a value, it holds the grid size too
    items = [['Grid', f'{commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID)} x {commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID)}']]
    if commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID) and compartmentLayout.isCustomized(compartmentPockets):
        items.extend([f'Compartment {index}', compartmentLayout.describe(item)] for (index, item) in enumerate(compartmentPockets, 1))
    settings.append({'title': 'Compartments', 'items': items})
    if isShaped():
        # the drawing as text, front row last like it's shown
        cells = set(shapeCells())
        (columnCount, rowCount) = feetGridSize()
        rows = [
            ''.join('#' if (x, y) in cells else '.' for x in range(columnCount))
            for y in reversed(range(rowCount))
        ]
        settings.append({'title': 'Shape', 'items': [[f'Row {index}', row] for (index, row) in zip(reversed(range(1, len(rows) + 1)), rows)]})
    return settings

def reportConfig(state: InputState | None) -> str | None:
    """The settings of a failed build as a config file, to build it again from the report"""
    if state is None:
        return None
    return configJson.configText(configJson.GENERATOR_BIN, configJson.stateToJson(configJson.GENERATOR_BIN, state), tagUtils.getGeneratorVersion())

def buildWorkflow(isPreview: bool) -> str:
    """How the dialog came to build, like a clone's preview or the OK of a rebuild, with configs loaded into it"""
    loaded = f', loaded {", ".join(loadedConfigs)}' if len(loadedConfigs) > 0 else ''
    return f'{dialogWorkflow}{loaded}, {"preview" if isPreview else "OK"}'

def rebuiltConfig() -> str | None:
    """The config the bin being rebuilt was built with, from its tag, for the report of a failed rebuild"""
    if rebuildBodyToken is None:
        return None
    try:
        tag = tagUtils.readBodyTag(findRebuildBody(adsk.fusion.Design.cast(app.activeProduct)))
        if tag is None or not isinstance(tag[1].get('config'), dict):
            return None
        return configJson.configText(configJson.GENERATOR_BIN, tag[1]['config'], str(tag[1].get('generatorVersion') or ''))
    except Exception as err:
        futil.log(f'{CMD_NAME} config of the rebuilt bin not read, {err}')
        return None

def getInputsState() -> InputState:
    def angle(inputId: str) -> float:
        return app.activeProduct.unitsManager.evaluateExpression(str(commandUIState.getState(inputId)), 'deg')
    return InputState(
        **{field: commandUIState.getState(inputId) for (field, inputId) in STATE_INPUT_IDS.items()},
        **{field: angle(inputId) for (field, inputId) in STATE_ANGLE_INPUT_IDS.items()},
        compartmentsX=commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID),
        compartmentsY=commandUIState.getState(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID),
        showCompartmentsLayout=commandUIState.getState(BIN_COMPARTMENTS_SHOW_LAYOUT_ID),
        compartmentPockets=compartmentPockets,
        hasCustomShape=commandUIState.getState(BIN_SHAPE_CUSTOM_ID),
        shapeCells=binShapeCells,
    )

def applyInputsState(state: InputState):
    """Sets the dialog state to a state from getInputsState, the inputs follow on refreshUi"""
    global compartmentPockets
    global binShapeCells
    for (field, inputId) in STATE_INPUT_IDS.items():
        commandUIState.setValue(inputId, getattr(state, field))
    for (field, inputId) in STATE_ANGLE_INPUT_IDS.items():
        commandUIState.setValue(inputId, angleExpression(getattr(state, field)))
    commandUIState.setValue(BIN_COMPARTMENTS_GRID_BASE_WIDTH_ID, state.compartmentsX)
    commandUIState.setValue(BIN_COMPARTMENTS_GRID_BASE_LENGTH_ID, state.compartmentsY)
    commandUIState.setValue(BIN_COMPARTMENTS_SHOW_LAYOUT_ID, state.showCompartmentsLayout)
    commandUIState.setValue(BIN_SHAPE_CUSTOM_ID, state.hasCustomShape)
    compartmentPockets = list(state.compartmentPockets)
    binShapeCells = list(state.shapeCells)

def angleExpression(angle: float) -> str:
    """An angle in radians as the dialog keeps it, see STATE_ANGLE_INPUT_IDS"""
    return f'{math.degrees(angle):g} deg'

def startWithConfig(settings: dict):
    """Opens the dialog with the config of a body's tag by field name, see configJson.stateToJson and readConfig"""
    global pendingConfig
    pendingConfig = settings
    ui.commandDefinitions.itemById(CMD_ID).execute()

def startRebuild(body: adsk.fusion.BRepBody, tag: dict):
    """
    Opens the dialog with the settings of the bin the body is of, its tag value, to rebuild it in place, see
    binBuilder.rebuildBin. Its parameters may have been changed since, their values replace the settings
    """
    global pendingRebuildBody
    design = adsk.fusion.Design.cast(app.activeProduct)
    settings = binBuilder.configWithParameters(tag['config'], tag.get('parameters'), design.userParameters.itemByName)
    pendingRebuildBody = body
    startWithConfig(settings)

def findRebuildBody(design: adsk.fusion.Design) -> adsk.fusion.BRepBody:
    return rebuildUtils.findBodyByToken(design, rebuildBodyToken)

def configFileName(settings: dict) -> str:
    """The name a saved file of these settings starts with, as the dialog's Save to file names it"""
    defaults = configJson.stateToJson(configJson.GENERATOR_BIN, DEFAULT_STATE)
    known = {name: value for (name, value) in settings.items() if name in defaults}
    return binBuilder.binDisplayName(configJson.stateFromJson(configJson.GENERATOR_BIN, InputState, {**defaults, **known}))

def configChoices() -> dict[str, configJson.Choice]:
    """The options of the dropdowns with the dialog's first defaults, see initDefaultUiState"""
    iconNames = [labelGenerator.LABEL_ICON_NONE] + [icon.name for group in labelGenerator.listIconGroups() for icon in group]
    return {
        'binType': configJson.Choice([BIN_TYPE_HOLLOW, BIN_TYPE_SHELLED, BIN_TYPE_SOLID], DEFAULT_STATE.binType),
        'labelIcon': configJson.Choice(iconNames, DEFAULT_STATE.labelIcon),
        'labelStyle': configJson.Choice(labelGenerator.LABEL_STYLES, DEFAULT_STATE.labelStyle),
        'lipType': configJson.Choice(LIP_TYPES, DEFAULT_STATE.lipType),
        'placement': configJson.Choice(binBuilder.PLACEMENT_OPTIONS, DEFAULT_STATE.placement),
    }

def readConfig(text: str, source: str, isFromTag: bool = False) -> InputState | None:
    """The state of a config, none when it can't be read, see configButtons.readConfig"""
    return configButtons.readConfig(text, source, configJson.GENERATOR_BIN, InputState, getInputsState(), configChoices(), isFromTag)

def applyPendingConfig():
    global pendingConfig
    if pendingConfig is None:
        return
    state = readConfig(configJson.configText(configJson.GENERATOR_BIN, pendingConfig), i18n.value('Rebuilding' if rebuildBodyToken is not None else 'Cloned'), isFromTag=True)
    pendingConfig = None
    if state is not None:
        applyInputsState(state)

def generateBin(args: adsk.core.CommandEventArgs, isPreview: bool):
    startTime = time.perf_counter()
    settings = snapshotSettings(args.command.commandInputs)
    # the settings come first, so a failing build can be reproduced from the log
    commonUtils.fileLog(f'{CMD_NAME} generating, {buildWorkflow(isPreview)}, with settings:\n{settingsUtils.settingsText(settings)}')
    state = None
    global builtBodies
    global rebuildNotes
    builtBodies = []
    rebuildNotes = []

    try:
        state = getInputsState()
        des = adsk.fusion.Design.cast(app.activeProduct)
        # the new bin's component is active while it's built, the one active before is again afterwards
        with commonUtils.keepActiveComponent(des):
            if rebuildBodyToken is not None:
                (builtBodies, rebuildNotes) = binBuilder.rebuildBin(des, findRebuildBody(des), state, settings, isPreview)
            else:
                builtBodies = binBuilder.buildBin(des, state, settings)
        futil.log(f'{CMD_NAME} {binBuilder.binDisplayName(state)} generated in {time.perf_counter() - startTime:.3f}s')
    except UnsupportedDesignTypeException as err:
        args.executeFailed = True
        args.executeFailedMessage = i18n.t('common.design_type_is_unsupported_projects')
        return False
    except Exception as err:
        args.executeFailed = True
        args.executeFailedMessage = f'{html.escape(errorReport.errorMessage(err))}<br>' + i18n.t('bin.see_the_panel_to_copy', palette=i18n.value(errorPalette.PALETTE_TITLE))
        commonUtils.fileLog(f'{CMD_NAME} Error occurred, {err}, {getErrorMessage()}')
        errorPalette.show(i18n.t('common.failed', name=CMD_NAME), err, reportConfig(state), buildWorkflow(isPreview), rebuiltConfig())
        return False
    return True
