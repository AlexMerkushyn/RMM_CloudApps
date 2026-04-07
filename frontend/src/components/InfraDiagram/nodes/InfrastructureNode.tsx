import React, { memo, useState, useCallback } from 'react';
import { Handle, Position, NodeProps } from '@xyflow/react';
import {
  Box, Typography, TextField, Tooltip, Paper
} from '@mui/material';

// Mega import from MUI representing our 81 shapes
import CheckBoxOutlineBlankIcon from '@mui/icons-material/CheckBoxOutlineBlank';
import RadioButtonUncheckedIcon from '@mui/icons-material/RadioButtonUnchecked';
import ChangeHistoryIcon from '@mui/icons-material/ChangeHistory';
import CloudOutlinedIcon from '@mui/icons-material/CloudOutlined';
import InsertDriveFileOutlinedIcon from '@mui/icons-material/InsertDriveFileOutlined';
import ChatBubbleOutlineIcon from '@mui/icons-material/ChatBubbleOutline';
import TextFormatIcon from '@mui/icons-material/TextFormat';
import ArrowRightAltIcon from '@mui/icons-material/ArrowRightAlt';
import KeyboardBackspaceIcon from '@mui/icons-material/KeyboardBackspace';
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward';
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward';
import SyncAltIcon from '@mui/icons-material/SyncAlt';
import SwapHorizIcon from '@mui/icons-material/SwapHoriz';
import SubdirectoryArrowRightIcon from '@mui/icons-material/SubdirectoryArrowRight';
import Crop169Icon from '@mui/icons-material/Crop169';
import DescriptionIcon from '@mui/icons-material/Description';
import ViewWeekIcon from '@mui/icons-material/ViewWeek';
import AdjustIcon from '@mui/icons-material/Adjust';
import StorageIcon from '@mui/icons-material/Storage';
import DnsIcon from '@mui/icons-material/Dns';
import LanguageIcon from '@mui/icons-material/Language';
import SourceIcon from '@mui/icons-material/Source';
import ContactsIcon from '@mui/icons-material/Contacts';
import RouterIcon from '@mui/icons-material/Router';
import LanIcon from '@mui/icons-material/Lan';
import DeviceHubIcon from '@mui/icons-material/DeviceHub';
import WifiIcon from '@mui/icons-material/Wifi';
import SettingsEthernetIcon from '@mui/icons-material/SettingsEthernet';
import FilterTiltShiftIcon from '@mui/icons-material/FilterTiltShift';
import SensorsIcon from '@mui/icons-material/Sensors';
import SecurityIcon from '@mui/icons-material/Security';
import LockIcon from '@mui/icons-material/Lock';
import CameraAltIcon from '@mui/icons-material/CameraAlt';
import EnhancedEncryptionIcon from '@mui/icons-material/EnhancedEncryption';
import VerifiedUserIcon from '@mui/icons-material/VerifiedUser';
import FingerprintIcon from '@mui/icons-material/Fingerprint';
import ComputerIcon from '@mui/icons-material/Computer';
import LaptopMacIcon from '@mui/icons-material/LaptopMac';
import MonitorIcon from '@mui/icons-material/Monitor';
import PrintIcon from '@mui/icons-material/Print';
import PhoneAndroidIcon from '@mui/icons-material/PhoneAndroid';
import TabletMacIcon from '@mui/icons-material/TabletMac';
import PhoneInTalkIcon from '@mui/icons-material/PhoneInTalk';
import CloudIcon from '@mui/icons-material/Cloud';
import CloudQueueIcon from '@mui/icons-material/CloudQueue';
import ViewInArIcon from '@mui/icons-material/ViewInAr';
import DeveloperBoardIcon from '@mui/icons-material/DeveloperBoard';
import BackupIcon from '@mui/icons-material/Backup';
import SaveIcon from '@mui/icons-material/Save';
import SdStorageIcon from '@mui/icons-material/SdStorage';
import PersonIcon from '@mui/icons-material/Person';
import GroupIcon from '@mui/icons-material/Group';
import DomainIcon from '@mui/icons-material/Domain';
import SettingsIcon from '@mui/icons-material/Settings';
import TerminalIcon from '@mui/icons-material/Terminal';
import CodeIcon from '@mui/icons-material/Code';
import WebhookIcon from '@mui/icons-material/Webhook';
import ApiIcon from '@mui/icons-material/Api';
import MemoryIcon from '@mui/icons-material/Memory';
import ExtensionIcon from '@mui/icons-material/Extension';
import VpnKeyIcon from '@mui/icons-material/VpnKey';
import AccountTreeIcon from '@mui/icons-material/AccountTree';
import FiberManualRecordIcon from '@mui/icons-material/FiberManualRecord';

const ICON_MAP: Record<string, React.ReactNode> = {
  // Basic
  rect: <CheckBoxOutlineBlankIcon fontSize="large" />,
  circle: <RadioButtonUncheckedIcon fontSize="large" />,
  triangle: <ChangeHistoryIcon fontSize="large" />,
  cloud_outline: <CloudOutlinedIcon fontSize="large" />,
  document: <InsertDriveFileOutlinedIcon fontSize="large" />,
  note: <ChatBubbleOutlineIcon fontSize="large" />,
  text: <TextFormatIcon fontSize="large" />,
  // Arrows
  arrow_right: <ArrowRightAltIcon fontSize="large" />,
  arrow_left: <KeyboardBackspaceIcon fontSize="large" />,
  arrow_up: <ArrowUpwardIcon fontSize="large" />,
  arrow_down: <ArrowDownwardIcon fontSize="large" />,
  arrow_double: <SwapHorizIcon fontSize="large" />,
  arrow_sync: <SyncAltIcon fontSize="large" />,
  arrow_curve: <SubdirectoryArrowRightIcon fontSize="large" />,
  // Flowchart
  flow_process: <Crop169Icon fontSize="large" />,
  flow_data: <DescriptionIcon fontSize="large" />,
  flow_predefined: <ViewWeekIcon fontSize="large" />,
  flow_term: <AdjustIcon fontSize="large" />,
  flow_tree: <AccountTreeIcon fontSize="large" />,
  // Servers & DB
  server: <StorageIcon fontSize="large" />,
  vm: <DeveloperBoardIcon fontSize="large" />,
  dns: <DnsIcon fontSize="large" />,
  web: <LanguageIcon fontSize="large" />,
  database: <SourceIcon fontSize="large" />,
  ad: <ContactsIcon fontSize="large" />,
  cpu: <MemoryIcon fontSize="large" />,
  // Network
  router: <RouterIcon fontSize="large" />,
  switch: <LanIcon fontSize="large" />,
  l3switch: <FilterTiltShiftIcon fontSize="large" />,
  hub: <DeviceHubIcon fontSize="large" />,
  wifi: <WifiIcon fontSize="large" />,
  loadbalancer: <SettingsEthernetIcon fontSize="large" />,
  gateway: <SensorsIcon fontSize="large" />,
  // Security
  firewall: <SecurityIcon fontSize="large" />,
  vpn: <LockIcon fontSize="large" />,
  encryption: <EnhancedEncryptionIcon fontSize="large" />,
  iam: <VerifiedUserIcon fontSize="large" />,
  vpnkey: <VpnKeyIcon fontSize="large" />,
  biometric: <FingerprintIcon fontSize="large" />,
  camera: <CameraAltIcon fontSize="large" />,
  // Endpoints
  computer: <ComputerIcon fontSize="large" />,
  laptop: <LaptopMacIcon fontSize="large" />,
  monitor: <MonitorIcon fontSize="large" />,
  tablet: <TabletMacIcon fontSize="large" />,
  mobile: <PhoneAndroidIcon fontSize="large" />,
  phone: <PhoneInTalkIcon fontSize="large" />,
  printer: <PrintIcon fontSize="large" />,
  // Cloud & Compute
  cloud: <CloudIcon fontSize="large" />,
  cloud_queue: <CloudQueueIcon fontSize="large" />,
  container: <ViewInArIcon fontSize="large" />,
  extension: <ExtensionIcon fontSize="large" />,
  // Storage & Backup
  nas: <SaveIcon fontSize="large" />,
  sdstorage: <SdStorageIcon fontSize="large" />,
  backup: <BackupIcon fontSize="large" />,
  // DevOps
  api: <ApiIcon fontSize="large" />,
  webhook: <WebhookIcon fontSize="large" />,
  code: <CodeIcon fontSize="large" />,
  terminal: <TerminalIcon fontSize="large" />,
  // General / Users
  user: <PersonIcon fontSize="large" />,
  group: <GroupIcon fontSize="large" />,
  building: <DomainIcon fontSize="large" />,
  settings: <SettingsIcon fontSize="large" />,
  
  default: <FiberManualRecordIcon fontSize="large" />,
};

interface InfraNodeData {
  label: string;
  deviceType?: string;
  ip?: string;
  description?: string;
  color?: string;
  iconKey?: string;
  vlan?: string;
  vlanColor?: string;
  readOnly?: boolean;
  onChange?: (id: string, newLabel: string) => void;
  [key: string]: unknown;
}

const InfrastructureNode = memo(({ id, data, selected }: NodeProps) => {
  const nodeData = data as InfraNodeData;
  const [isEditing, setIsEditing] = useState(false);
  const [editValue, setEditValue] = useState(nodeData.label || '');
  const [hovered, setHovered] = useState(false);

  const handleDoubleClick = useCallback(() => {
    if (nodeData.readOnly) return;
    setEditValue(nodeData.label || '');
    setIsEditing(true);
  }, [nodeData.label, nodeData.readOnly]);

  const handleBlur = useCallback(() => {
    setIsEditing(false);
    if (nodeData.onChange) {
      nodeData.onChange(id, editValue);
    }
  }, [editValue, id, nodeData]);

  const handleKeyDown = useCallback((e: React.KeyboardEvent) => {
    if (e.key === 'Enter') {
      handleBlur();
    }
    if (e.key === 'Escape') {
      setIsEditing(false);
      setEditValue(nodeData.label || '');
    }
  }, [handleBlur, nodeData.label]);

  const iconKey = nodeData.iconKey || 'default';
  const icon = ICON_MAP[iconKey] || ICON_MAP['default'];
  const bgColor = nodeData.color || '#ffffff';
  
  const hasVlan = Boolean(nodeData.vlan && nodeData.vlan.trim() !== '');
  const vlanBorderColor = hasVlan && nodeData.vlanColor ? nodeData.vlanColor : 'transparent';
  
  // No border for pure text notes, else standard border
  const isTextOnly = iconKey === 'text';
  const borderColor = selected ? '#1976d2' : hovered ? '#90caf9' : isTextOnly ? 'transparent' : '#e0e0e0';
  const shadow = isTextOnly ? 0 : (selected ? 4 : 1);

  return (
    <Paper
      elevation={shadow}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      sx={{
        width: 110,
        minHeight: 90,
        borderRadius: 2,
        border: `2px solid ${borderColor}`,
        borderTop: hasVlan && !isTextOnly ? `3px solid ${vlanBorderColor}` : `2px solid ${borderColor}`,
        borderLeft: hasVlan && !isTextOnly ? `3px solid ${vlanBorderColor}` : `2px solid ${borderColor}`,
        backgroundColor: bgColor,
        cursor: 'grab',
        transition: 'border-color 0.2s, box-shadow 0.2s',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        p: 1,
        position: 'relative',
        userSelect: 'none',
      }}
    >
      {/* Connection handles — visible on hover (or selected) but hidden in read-only mode */}
      {(['top', 'bottom', 'left', 'right'] as const).map((pos) => (
        <Handle
          key={pos}
          type={pos === 'top' || pos === 'left' ? 'target' : 'source'}
          position={Position[pos.charAt(0).toUpperCase() + pos.slice(1) as keyof typeof Position]}
          id={pos}
          style={{
            opacity: (!nodeData.readOnly && (hovered || selected)) ? 1 : 0,
            transition: 'opacity 0.2s',
            width: 10,
            height: 10,
            background: '#1976d2',
            border: '2px solid #fff',
            pointerEvents: nodeData.readOnly ? 'none' : 'auto'
          }}
        />
      ))}

      {/* Icon */}
      <Box sx={{ color: selected ? '#1976d2' : 'text.secondary', mb: 0.5 }}>
        {icon}
      </Box>

      {/* Label — editable on double click */}
      {isEditing ? (
        <TextField
          autoFocus
          size="small"
          value={editValue}
          onChange={(e) => setEditValue(e.target.value)}
          onBlur={handleBlur}
          onKeyDown={handleKeyDown}
          inputProps={{ className: 'nodrag', style: { textAlign: 'center', fontSize: 11, padding: '2px 4px' } }}
          sx={{ width: '100%', '& .MuiInputBase-root': { fontSize: 11 } }}
        />
      ) : (
        <Tooltip title={nodeData.ip ? `IP: ${nodeData.ip}` : ''} placement="bottom" arrow>
          <Typography
            variant="caption"
            onDoubleClick={handleDoubleClick}
            sx={{
              textAlign: 'center',
              fontWeight: 500,
              lineHeight: 1.2,
              maxWidth: 100,
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              display: '-webkit-box',
              WebkitLineClamp: isTextOnly ? 4 : 2,
              WebkitBoxOrient: 'vertical',
              cursor: 'text',
              color: isTextOnly && !nodeData.label ? 'transparent' : 'inherit',
            }}
          >
            {nodeData.label || (isTextOnly ? 'טקסט' : 'התקן')}
          </Typography>
        </Tooltip>
      )}

      {/* IP badge */}
      {nodeData.ip && !isEditing && !isTextOnly && (
        <Typography variant="caption" sx={{ fontSize: 9, color: 'text.disabled', mt: 0.25 }}>
          {nodeData.ip}
        </Typography>
      )}
    </Paper>
  );
});

InfrastructureNode.displayName = 'InfrastructureNode';

export default InfrastructureNode;
