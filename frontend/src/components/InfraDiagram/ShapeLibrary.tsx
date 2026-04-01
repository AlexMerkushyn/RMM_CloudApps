import React, { useState } from 'react';
import { Box, Typography, List, ListItem, Tooltip, Paper, Accordion, AccordionSummary, AccordionDetails } from '@mui/material';
import ExpandMoreIcon from '@mui/icons-material/ExpandMore';

// MUI Icons - Massive Library Import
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
import LayersIcon from '@mui/icons-material/Layers';

interface ShapeItem {
    label: string;
    iconKey: string;
    icon: React.ReactNode;
    deviceType: string;
    color?: string;
}

const CATEGORIES: { title: string; id: string; items: ShapeItem[] }[] = [
    {
        title: 'צורות בסיסיות (Basic)',
        id: 'basic',
        items: [
            { label: 'מלבן', iconKey: 'rect', icon: <CheckBoxOutlineBlankIcon />, deviceType: 'basic_rect', color: '#ffffff' },
            { label: 'מעגל', iconKey: 'circle', icon: <RadioButtonUncheckedIcon />, deviceType: 'basic_circle', color: '#ffffff' },
            { label: 'משולש', iconKey: 'triangle', icon: <ChangeHistoryIcon />, deviceType: 'basic_triangle', color: '#ffffff' },
            { label: 'ענן', iconKey: 'cloud_outline', icon: <CloudOutlinedIcon />, deviceType: 'basic_cloud', color: '#ffffff' },
            { label: 'מסמך', iconKey: 'document', icon: <InsertDriveFileOutlinedIcon />, deviceType: 'basic_document', color: '#ffffff' },
            { label: 'הערה', iconKey: 'note', icon: <ChatBubbleOutlineIcon />, deviceType: 'basic_note', color: '#fff9c4' },
            { label: 'טקסט', iconKey: 'text', icon: <TextFormatIcon />, deviceType: 'basic_text', color: 'transparent' },
        ]
    },
    {
        title: 'חיצים (Arrows)',
        id: 'arrows',
        items: [
            { label: 'חץ ימינה', iconKey: 'arrow_right', icon: <ArrowRightAltIcon />, deviceType: 'arrow_right' },
            { label: 'חץ שמאלה', iconKey: 'arrow_left', icon: <KeyboardBackspaceIcon />, deviceType: 'arrow_left' },
            { label: 'חץ למעלה', iconKey: 'arrow_up', icon: <ArrowUpwardIcon />, deviceType: 'arrow_up' },
            { label: 'חץ למטה', iconKey: 'arrow_down', icon: <ArrowDownwardIcon />, deviceType: 'arrow_down' },
            { label: 'דו-כיווני', iconKey: 'arrow_double', icon: <SwapHorizIcon />, deviceType: 'arrow_double' },
            { label: 'סנכרון', iconKey: 'arrow_sync', icon: <SyncAltIcon />, deviceType: 'arrow_sync' },
            { label: 'חץ עוקף', iconKey: 'arrow_curve', icon: <SubdirectoryArrowRightIcon />, deviceType: 'arrow_curve' },
        ]
    },
    {
        title: 'תרשים זרימה (Flowchart)',
        id: 'flowchart',
        items: [
            { label: 'תהליך', iconKey: 'flow_process', icon: <Crop169Icon />, deviceType: 'flow_process' },
            { label: 'נתונים', iconKey: 'flow_data', icon: <DescriptionIcon />, deviceType: 'flow_data' },
            { label: 'תהליך מוגדר', iconKey: 'flow_predefined', icon: <ViewWeekIcon />, deviceType: 'flow_predefined' },
            { label: 'התחלה / סיום', iconKey: 'flow_term', icon: <AdjustIcon />, deviceType: 'flow_term', color: '#ffebee' },
            { label: 'עץ החלטות', iconKey: 'flow_tree', icon: <AccountTreeIcon />, deviceType: 'flow_tree' },
        ]
    },
    {
        title: 'שרתים ועיבוד',
        id: 'servers',
        items: [
            { label: 'שרת פיזי', iconKey: 'server', icon: <StorageIcon />, deviceType: 'server' },
            { label: 'שרת וירטואלי (VM)', iconKey: 'vm', icon: <DeveloperBoardIcon />, deviceType: 'vm', color: '#e8eaf6' },
            { label: 'DNS', iconKey: 'dns', icon: <DnsIcon />, deviceType: 'dns' },
            { label: 'שרת Web', iconKey: 'web', icon: <LanguageIcon />, deviceType: 'webserver' },
            { label: 'בסיס נתונים (App)', iconKey: 'database', icon: <SourceIcon />, deviceType: 'database', color: '#e1f5fe' },
            { label: 'Active Directory', iconKey: 'ad', icon: <ContactsIcon />, deviceType: 'ad', color: '#fff3e0' },
            { label: 'מעבד / CPU', iconKey: 'cpu', icon: <MemoryIcon />, deviceType: 'cpu' },
        ],
    },
    {
        title: 'רשת ותקשורת',
        id: 'network',
        items: [
            { label: 'ראוטר', iconKey: 'router', icon: <RouterIcon />, deviceType: 'router' },
            { label: 'סוויץ׳', iconKey: 'switch', icon: <LanIcon />, deviceType: 'switch' },
            { label: 'L3 סוויץ׳ / Core', iconKey: 'l3switch', icon: <FilterTiltShiftIcon />, deviceType: 'l3switch' },
            { label: 'האב (Hub)', iconKey: 'hub', icon: <DeviceHubIcon />, deviceType: 'hub' },
            { label: 'Wi-Fi / AP', iconKey: 'wifi', icon: <WifiIcon />, deviceType: 'wifi' },
            { label: 'Load Balancer', iconKey: 'loadbalancer', icon: <SettingsEthernetIcon />, deviceType: 'loadbalancer' },
            { label: 'גשר/Gateway', iconKey: 'gateway', icon: <SensorsIcon />, deviceType: 'gateway' },
        ],
    },
    {
        title: 'אבטחת מידע',
        id: 'security',
        items: [
            { label: 'חומת אש (FW)', iconKey: 'firewall', icon: <SecurityIcon />, deviceType: 'firewall', color: '#fbe9e7' },
            { label: 'VPN / מנהרה', iconKey: 'vpn', icon: <LockIcon />, deviceType: 'vpn', color: '#fce4ec' },
            { label: 'הצפנה', iconKey: 'encryption', icon: <EnhancedEncryptionIcon />, deviceType: 'encryption' },
            { label: 'זהות/IAM', iconKey: 'iam', icon: <VerifiedUserIcon />, deviceType: 'iam' },
            { label: 'מפתח אבטחה', iconKey: 'vpnkey', icon: <VpnKeyIcon />, deviceType: 'vpnkey' },
            { label: 'ביומטרי', iconKey: 'biometric', icon: <FingerprintIcon />, deviceType: 'biometric' },
            { label: 'מצלמת אבטחה', iconKey: 'camera', icon: <CameraAltIcon />, deviceType: 'camera' },
        ],
    },
    {
        title: 'עמדות קצה',
        id: 'endpoints',
        items: [
            { label: 'מחשב נייח', iconKey: 'computer', icon: <ComputerIcon />, deviceType: 'workstation' },
            { label: 'מחשב נייד', iconKey: 'laptop', icon: <LaptopMacIcon />, deviceType: 'laptop' },
            { label: 'מסך', iconKey: 'monitor', icon: <MonitorIcon />, deviceType: 'monitor' },
            { label: 'טאבלט', iconKey: 'tablet', icon: <TabletMacIcon />, deviceType: 'tablet' },
            { label: 'סמארטפון', iconKey: 'mobile', icon: <PhoneAndroidIcon />, deviceType: 'mobile' },
            { label: 'טלפון IP', iconKey: 'phone', icon: <PhoneInTalkIcon />, deviceType: 'phone' },
            { label: 'מדפסת', iconKey: 'printer', icon: <PrintIcon />, deviceType: 'printer' },
        ],
    },
    {
        title: 'ענן ווירטואליזציה',
        id: 'cloud',
        items: [
            { label: 'ענן (Public)', iconKey: 'cloud', icon: <CloudIcon />, deviceType: 'cloud', color: '#e8f5e9' },
            { label: 'ענן (Private)', iconKey: 'cloud_queue', icon: <CloudQueueIcon />, deviceType: 'private_cloud' },
            { label: 'קונטיינר (Docker)', iconKey: 'container', icon: <ViewInArIcon />, deviceType: 'container', color: '#e0f7fa' },
            { label: 'מודול (Add-on)', iconKey: 'extension', icon: <ExtensionIcon />, deviceType: 'extension' },
        ],
    },
    {
        title: 'אחסון וגיבוי',
        id: 'storage',
        items: [
            { label: 'NAS / SAN', iconKey: 'nas', icon: <SaveIcon />, deviceType: 'storage' },
            { label: 'כונן חיצוני', iconKey: 'sdstorage', icon: <SdStorageIcon />, deviceType: 'external_storage' },
            { label: 'שרת גיבוי', iconKey: 'backup', icon: <BackupIcon />, deviceType: 'backup', color: '#e3f2fd' },
        ],
    },
    {
        title: 'קוד, API ו-DevOps',
        id: 'devops',
        items: [
            { label: 'API Gateway', iconKey: 'api', icon: <ApiIcon />, deviceType: 'api' },
            { label: 'Webhook', iconKey: 'webhook', icon: <WebhookIcon />, deviceType: 'webhook' },
            { label: 'קוד מקור', iconKey: 'code', icon: <CodeIcon />, deviceType: 'code' },
            { label: 'טרמינל / CLI', iconKey: 'terminal', icon: <TerminalIcon />, deviceType: 'terminal' },
        ]
    },
    {
        title: 'משתמשים וארגון',
        id: 'org',
        items: [
            { label: 'קבוצה במפה', iconKey: 'vlan', icon: <LayersIcon />, deviceType: 'vlan_group', color: '#1976d2' },
            { label: 'משתמש', iconKey: 'user', icon: <PersonIcon />, deviceType: 'user' },
            { label: 'קבוצה', iconKey: 'group', icon: <GroupIcon />, deviceType: 'group' },
            { label: 'משרד/בניין', iconKey: 'building', icon: <DomainIcon />, deviceType: 'building' },
            { label: 'הגדרות', iconKey: 'settings', icon: <SettingsIcon />, deviceType: 'settings' },
        ],
    },
];

interface ShapeLibraryProps {
    onDragStart: (event: React.DragEvent, nodeData: { label: string; iconKey: string; deviceType: string; color?: string }) => void;
    readOnly?: boolean;
}

export const ShapeLibrary: React.FC<ShapeLibraryProps> = ({ onDragStart, readOnly = false }) => {
    const [expanded, setExpanded] = useState<string | false>('basic');

    const handleChange = (panel: string) => (event: React.SyntheticEvent, isExpanded: boolean) => {
        setExpanded(isExpanded ? panel : false);
    };

    return (
        <Paper
            elevation={0}
            sx={{
                width: 220, // Wider for draw.io style
                minWidth: 220,
                height: '100%',
                overflowY: 'auto',
                borderRight: '1px solid',
                borderColor: 'divider',
                display: 'flex',
                flexDirection: 'column',
                bgcolor: 'background.paper',
            }}
        >
            <Box sx={{ p: 1, borderBottom: '1px solid', borderColor: 'divider', flexShrink: 0 }}>
                <Typography variant="caption" fontWeight={700} color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: 0.5 }}>
                    ספריית רכיבים (Shapes)
                </Typography>
            </Box>

            <Box sx={{ flex: 1, overflowY: 'auto' }}>
                {readOnly ? (
                    <Box sx={{ p: 3, textAlign: 'center' }}>
                        <Typography variant="body2" color="text.secondary" sx={{ fontStyle: 'italic' }}>
                            מצב תצוגה בלבד. לא ניתן להוסיף רכיבים חדשים.
                        </Typography>
                    </Box>
                ) : (
                    CATEGORIES.map((category) => (
                        <Accordion
                            key={category.id}
                            expanded={expanded === category.id}
                            onChange={handleChange(category.id)}
                            disableGutters
                            elevation={0}
                            square
                            sx={{
                                borderBottom: '1px solid',
                                borderColor: 'divider',
                                '&:before': { display: 'none' },
                                '& .MuiAccordionSummary-root': {
                                    minHeight: '32px !important',
                                    height: 32,
                                    bgcolor: 'grey.50',
                                    flexDirection: 'row-reverse',
                                    px: 1,
                                    gap: 1,
                                },
                                '& .MuiAccordionSummary-content': { m: '0 !important' },
                                '& .MuiAccordionDetails-root': { p: 0, bgcolor: 'white' }
                            }}
                        >
                            <AccordionSummary expandIcon={<ExpandMoreIcon sx={{ fontSize: 16 }} />}>
                                <Typography variant="caption" color="text.secondary" fontWeight={600}>
                                    {category.title}
                                </Typography>
                            </AccordionSummary>
                            <AccordionDetails>
                                <Box sx={{ display: 'flex', flexWrap: 'wrap', p: 1, gap: 0.5 }}>
                                    {category.items.map((item) => (
                                        <Tooltip key={item.iconKey} title={`גרור "${item.label}" אל הבד`} placement="top">
                                            <Box
                                                draggable
                                                onDragStart={(e) => onDragStart(e, {
                                                    label: item.label,
                                                    iconKey: item.iconKey,
                                                    deviceType: item.deviceType,
                                                    color: item.color,
                                                })}
                                                sx={{
                                                    width: 38,
                                                    height: 38,
                                                    display: 'flex',
                                                    alignItems: 'center',
                                                    justifyContent: 'center',
                                                    cursor: 'grab',
                                                    border: '1px solid transparent',
                                                    borderRadius: 1,
                                                    color: 'text.secondary',
                                                    '&:hover': {
                                                        bgcolor: 'action.hover',
                                                        borderColor: '#ccc',
                                                    },
                                                    '&:active': { cursor: 'grabbing' },
                                                    '& > svg': { fontSize: 24 }
                                                }}
                                            >
                                                {item.icon}
                                            </Box>
                                        </Tooltip>
                                    ))}
                                </Box>
                            </AccordionDetails>
                        </Accordion>
                    ))
                )}
            </Box>
        </Paper>
    );
};
