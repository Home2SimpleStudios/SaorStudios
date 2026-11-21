// Saor Studios UI kit — import everything from here:
//   import { Button, NumberField, toast } from '../../ui/index.js';
import { html } from '../lib/html.js';
import { ToastHost } from './Toast.js';
import { MenuHost } from './Menu.js';
import { TooltipHost } from './Tooltip.js';

export { Icon } from './Icon.js';
export { ICONS, ICON_NAMES } from './icons.js';
export { Button, IconButton, ToggleButton } from './Button.js';
export { Switch, Checkbox } from './Switch.js';
export { SegmentedControl } from './SegmentedControl.js';
export { Tabs } from './Tabs.js';
export { Slider } from './Slider.js';
export { NumberField } from './NumberField.js';
export { TextField, TextArea, Field } from './TextField.js';
export { Select } from './Select.js';
export { ColorField } from './ColorField.js';
export { Section } from './Section.js';
export { Dialog } from './Dialog.js';
export { MenuList, MenuHost, MenuButton, openMenu, openContextMenu, closeMenu } from './Menu.js';
export { Tooltip, TooltipHost } from './Tooltip.js';
export { toast, dismissToast, ToastHost } from './Toast.js';
export { ProgressBar } from './ProgressBar.js';
export { EmptyState } from './EmptyState.js';
export { Kbd, Badge } from './Kbd.js';
export { Splitter } from './Splitter.js';
export { getTheme, setTheme, toggleTheme, onThemeChange, token, tokenPx, useTheme } from './theme.js';

/** Mount once at the app root: toasts, menus and tooltips. */
export function KitHosts() {
  return html`<${MenuHost} /><${TooltipHost} /><${ToastHost} />`;
}
