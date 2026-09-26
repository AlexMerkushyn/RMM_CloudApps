import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Box, Button, Typography, Card, CardContent, Dialog, DialogTitle, DialogContent, DialogActions, FormControl, InputLabel, Select, MenuItem, TextField, IconButton, Grid, Divider } from '@mui/material';
import DeleteIcon from '@mui/icons-material/Delete';
import AddIcon from '@mui/icons-material/Add';
import { FormBuilder } from '@ginkgo-bioworks/react-json-schema-form-builder';
import { api, ExcelExportRule } from '../api/client';
import { useSnackbar } from 'notistack';
import { useAuth } from '../contexts/AuthContext';
import { checkPermission } from '../components/PermissionGuard';

export const FormBuilderPage = () => {
    const { id } = useParams<{ id: string }>();
    const { enqueueSnackbar } = useSnackbar();
    const { user } = useAuth();
    const canEdit = checkPermission(user, 'tickets.forms', 'write');

    // Default schema
    const [schema, setSchema] = useState<any>({
        type: 'object',
        properties: {}
    });
    const [uiSchema, setUiSchema] = useState<any>({});
    const [excelConfig, setExcelConfig] = useState<ExcelExportRule[]>([]);

    useEffect(() => {
        if (id) {
            api.getSchema(id).then(res => {
                setSchema(res.json_schema);
                setUiSchema(res.ui_schema);
                setExcelConfig(res.excel_export_config || []);
            }).catch(() => {
                enqueueSnackbar("יוצר סכמה חדשה עבור חברה זו", { variant: 'info' });
            });
        }
    }, [id]);

    const handleSave = async (newSchema: any, newUiSchema: any) => {
        try {
            if (id) {
                // The builder returns standard JSON Schema. 
                // We wrap it in our payload structure.
                await api.saveSchema(id, {
                    schema_type: "TICKET",
                    json_schema: JSON.parse(newSchema),
                    ui_schema: JSON.parse(newUiSchema),
                    excel_export_config: excelConfig
                });
                enqueueSnackbar("הסכמה נשמרה בהצלחה!", { variant: 'success' });
            }
        } catch (e) {
            enqueueSnackbar("שגיאה בשמירה", { variant: 'error' });
        }
    };

    // Copy Logic
    const [copyOpen, setCopyOpen] = useState(false);
    const [companies, setCompanies] = useState<any[]>([]);
    const [sourceCompany, setSourceCompany] = useState<string>('');

    const handleOpenCopy = async () => {
        try {
            const res = await api.getCompanies();
            // Filter out current company
            setCompanies(res.filter(c => c.id !== id));
            setCopyOpen(true);
        } catch (e) {
            enqueueSnackbar("שגיאה בטעינת חברות", { variant: 'error' });
        }
    };

    const handleCopy = async () => {
        if (id && sourceCompany) {
            try {
                const newSchemaStruct = await api.copySchema(id, sourceCompany);
                setSchema(newSchemaStruct.json_schema);
                setUiSchema(newSchemaStruct.ui_schema);
                enqueueSnackbar("התבנית הועתקה בהצלחה!", { variant: 'success' });
                setCopyOpen(false);
            } catch (e) {
                enqueueSnackbar("שגיאה בהעתקת תבנית", { variant: 'error' });
            }
        }
    };

    // Excel Logic
    const [excelDialogOpen, setExcelDialogOpen] = useState(false);

    const addRule = () => {
        setExcelConfig([...excelConfig, { filename: 'export.xlsx', mapping: [] }]);
    };

    const updateRule = (index: number, key: keyof ExcelExportRule, value: any) => {
        const newConfig = [...excelConfig];
        newConfig[index] = { ...newConfig[index], [key]: value };
        setExcelConfig(newConfig);
    };

    const removeRule = (index: number) => {
        const newConfig = [...excelConfig];
        newConfig.splice(index, 1);
        setExcelConfig(newConfig);
    };

    const addMapping = (ruleIndex: number) => {
        const newConfig = [...excelConfig];
        newConfig[ruleIndex].mapping.push({ form_field: '', excel_header: '' });
        setExcelConfig(newConfig);
    };

    const updateMapping = (ruleIndex: number, mapIndex: number, key: 'form_field' | 'excel_header', value: string) => {
        const newConfig = [...excelConfig];
        newConfig[ruleIndex].mapping[mapIndex][key] = value;
        setExcelConfig(newConfig);
    };

    const removeMapping = (ruleIndex: number, mapIndex: number) => {
        const newConfig = [...excelConfig];
        newConfig[ruleIndex].mapping.splice(mapIndex, 1);
        setExcelConfig(newConfig);
    };

    // Helper to flatten schema and allow easy lookup
    const traverseSchema = (schemaObj: any, prefix = '', result: Record<string, any> = {}) => {
        if (!schemaObj) return result;

        // Properties
        if (schemaObj.properties) {
            Object.keys(schemaObj.properties).forEach(key => {
                const fullKey = prefix ? `${prefix}.${key}` : key;
                result[fullKey] = schemaObj.properties[key];

                // Recurse if object
                if (schemaObj.properties[key].type === 'object') {
                    traverseSchema(schemaObj.properties[key], fullKey, result);
                }
            });
        }

        // Dependencies (Conditional Logic)
        if (schemaObj.dependencies) {
            Object.values(schemaObj.dependencies).forEach((dep: any) => {
                if (dep.oneOf) {
                    dep.oneOf.forEach((option: any) => {
                        traverseSchema(option, prefix, result);
                    });
                }
            });
        }

        // Deep traversal
        ['oneOf', 'anyOf', 'allOf'].forEach(combinator => {
            if (schemaObj[combinator]) {
                schemaObj[combinator].forEach((subSchema: any) => {
                    traverseSchema(subSchema, prefix, result);
                });
            }
        });

        return result;
    };

    const fieldMap = traverseSchema(schema);
    const formFields = Object.keys(fieldMap).sort();

    const getFieldSchema = (fieldPath: string): any => {
        return fieldMap[fieldPath] || null;
    };

    const renderTriggerValueInput = (rule: ExcelExportRule, idx: number) => {
        const fieldSchema = getFieldSchema(rule.trigger_field || '');
        const enums = fieldSchema?.enum || fieldSchema?.items?.enum || null;

        if (enums) {
            return (
                <FormControl fullWidth size="small">
                    <InputLabel>ערך טריגר</InputLabel>
                    <Select
                        value={rule.trigger_value || ''}
                        label="ערך טריגר"
                        onChange={(e) => updateRule(idx, 'trigger_value', e.target.value)}
                        disabled={!rule.trigger_field}
                    >
                        {enums.map((val: any) => (
                            <MenuItem key={val} value={val}>{val}</MenuItem>
                        ))}
                    </Select>
                </FormControl>
            );
        }

        return (
            <TextField
                label="ערך טריגר"
                fullWidth
                size="small"
                value={rule.trigger_value || ''}
                onChange={(e) => updateRule(idx, 'trigger_value', e.target.value)}
                disabled={!rule.trigger_field}
            />
        );
    };

    return (
        <Box p={3} height="100vh" display="flex" flexDirection="column">
            <Box display="flex" justifyContent="space-between" mb={2}>
                <Typography variant="h4">בונה טפסים</Typography>
                {canEdit && (
                    <Box>
                        <Button variant="outlined" onClick={() => setExcelDialogOpen(true)} sx={{ mr: 2 }}>
                            הגדרות Excel
                        </Button>
                        <Button variant="outlined" onClick={handleOpenCopy} sx={{ mr: 2 }}>
                            יבא תבנית מחברה אחרת
                        </Button>
                    </Box>
                )}
            </Box>
            <Card sx={{ flex: 1, overflow: 'hidden' }}>
                <CardContent sx={{ height: '100%', overflow: 'auto' }}>
                    <FormBuilder
                        schema={JSON.stringify(schema)}
                        uischema={JSON.stringify(uiSchema)}
                        onChange={(newSchema, newUiSchema) => {
                            setSchema(JSON.parse(newSchema));
                            setUiSchema(JSON.parse(newUiSchema));
                        }}
                        mods={{
                            labels: {
                                formNameLabel: "שם הטופס",
                                formDescriptionLabel: "תיאור הטופס",
                                objectNameLabel: "שם מערכת (System Name)",
                                displayNameLabel: "שם תצוגה",
                                descriptionLabel: "תיאור שדה",
                                inputTypeLabel: "סוג שדה",
                                addElementLabel: "הוסף אלמנט",
                                addSectionLabel: "הוסף אזור",
                            },
                            tooltipDescriptions: {
                                add: "לחץ להוספת אלמנט חדש לטופס",
                                cardObjectName: "שם השדה ב-JSON (חייב להיות ייחודי באנגלית)",
                                cardDisplayName: "הטקסט שהמשתמש יראה",
                                cardDescription: "הסבר נוסף למשתמש",
                                cardInputType: "סוג הקלט",
                                cardSectionObjectName: "שם האזור (אנגלית)",
                                cardSectionDisplayName: "כותרת האזור",
                                cardSectionDescription: "תיאור האזור",
                            }
                        }}
                    />
                </CardContent>
            </Card>
            {canEdit && (
                <Box mt={2} display="flex" justifyContent="flex-end">
                    <Button variant="contained" color="primary" onClick={() => handleSave(JSON.stringify(schema), JSON.stringify(uiSchema))}>
                        שמור תצורה
                    </Button>
                </Box>
            )}

            <Dialog open={copyOpen} onClose={() => setCopyOpen(false)}>
                <DialogTitle>יבוא תבנית</DialogTitle>
                <DialogContent sx={{ minWidth: 300, mt: 1 }}>
                    <FormControl fullWidth margin="dense">
                        <InputLabel>בחר חברה לחקות ממנה</InputLabel>
                        <Select
                            value={sourceCompany}
                            label="בחר חברה לחקות ממנה"
                            onChange={(e) => setSourceCompany(e.target.value)}
                        >
                            {companies.map(c => (
                                <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>
                            ))}
                        </Select>
                    </FormControl>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setCopyOpen(false)}>ביטול</Button>
                    <Button onClick={handleCopy} variant="contained">יבא</Button>
                </DialogActions>
            </Dialog>

            <Dialog open={excelDialogOpen} onClose={() => setExcelDialogOpen(false)} maxWidth="md" fullWidth>
                <DialogTitle>הגדרות ייצוא ל-Excel</DialogTitle>
                <DialogContent>
                    {excelConfig.map((rule, idx) => (
                        <Card key={idx} variant="outlined" sx={{ mb: 2, p: 2 }}>
                            <Grid container spacing={2} alignItems="center">
                                <Grid size={{ xs: 12, sm: 4 }}>
                                    <TextField
                                        label="שם קובץ (למשל entries.xlsx)"
                                        fullWidth
                                        size="small"
                                        value={rule.filename}
                                        onChange={(e) => updateRule(idx, 'filename', e.target.value)}
                                    />
                                </Grid>
                                <Grid size={{ xs: 12, sm: 4 }}>
                                    <FormControl fullWidth size="small">
                                        <InputLabel>שדה טריגר (אופציונלי)</InputLabel>
                                        <Select
                                            value={rule.trigger_field || ''}
                                            label="שדה טריגר (אופציונלי)"
                                            onChange={(e) => updateRule(idx, 'trigger_field', e.target.value)}
                                        >
                                            <MenuItem value=""><em>ללא (תמיד ייצא)</em></MenuItem>
                                            {formFields.map(f => (
                                                <MenuItem key={f} value={f}>{f}</MenuItem>
                                            ))}
                                        </Select>
                                    </FormControl>
                                </Grid>

                                <Grid size={{ xs: 12, sm: 4 }}>
                                    <FormControl fullWidth size="small">
                                        <InputLabel>שדה טריגר (אופציונלי)</InputLabel>
                                        <Select
                                            value={rule.trigger_field || ''}
                                            label="שדה טריגר (אופציונלי)"
                                            onChange={(e) => updateRule(idx, 'trigger_field', e.target.value)}
                                        >
                                            <MenuItem value=""><em>ללא (תמיד ייצא)</em></MenuItem>
                                            {formFields.map(f => (
                                                <MenuItem key={f} value={f}>{f}</MenuItem>
                                            ))}
                                        </Select>
                                    </FormControl>
                                </Grid>
                                <Grid size={{ xs: 12, sm: 4 }}>
                                    {renderTriggerValueInput(rule, idx)}
                                </Grid>
                            </Grid>

                            <Divider sx={{ my: 2 }} />

                            <Typography variant="subtitle2" gutterBottom>מיפוי עמודות (איזה מידע ייכנס לאיזו עמודה):</Typography>
                            {rule.mapping.map((map, mapIdx) => (
                                <Box key={mapIdx} display="flex" gap={2} mb={1} alignItems="center">
                                    <FormControl size="small" sx={{ minWidth: 150 }}>
                                        <InputLabel>שדה בטופס</InputLabel>
                                        <Select
                                            value={map.form_field}
                                            label="שדה בטופס"
                                            onChange={(e) => updateMapping(idx, mapIdx, 'form_field', e.target.value)}
                                        >
                                            {formFields.map(f => (
                                                <MenuItem key={f} value={f}>{f}</MenuItem>
                                            ))}
                                        </Select>
                                    </FormControl>
                                    <TextField
                                        label="כותרת ב-Excel"
                                        size="small"
                                        value={map.excel_header}
                                        onChange={(e) => updateMapping(idx, mapIdx, 'excel_header', e.target.value)}
                                    />
                                    <IconButton size="small" color="error" onClick={() => removeMapping(idx, mapIdx)}>
                                        <DeleteIcon />
                                    </IconButton>
                                </Box>
                            ))}
                            <Button size="small" startIcon={<AddIcon />} onClick={() => addMapping(idx)}>הוסף עמודה</Button>

                            <Box mt={2} display="flex" justifyContent="flex-end">
                                <Button size="small" startIcon={<DeleteIcon />} color="error" onClick={() => removeRule(idx)}>מחק כלל ייצוא</Button>
                            </Box>
                        </Card>
                    ))}

                    {excelConfig.length === 0 && (
                        <Typography color="textSecondary" align="center" sx={{ my: 4 }}>
                            לא הוגדרו כללי ייצוא.
                        </Typography>
                    )}

                    <Box mt={2} display="flex" justifyContent="center">
                        <Button variant="contained" startIcon={<AddIcon />} onClick={addRule}>הוסף כלל ייצוא חדש</Button>
                    </Box>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setExcelDialogOpen(false)}>סגור (נשמר בזיכרון)</Button>
                </DialogActions>
            </Dialog>
        </Box>
    );
};
