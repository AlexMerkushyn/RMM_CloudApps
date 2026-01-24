import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Box, Button, Typography, Card, CardContent, Dialog, DialogTitle, DialogContent, DialogActions, FormControl, InputLabel, Select, MenuItem } from '@mui/material';
import { FormBuilder } from '@ginkgo-bioworks/react-json-schema-form-builder';
import { api } from '../api/client';
import { useSnackbar } from 'notistack';

export const FormBuilderPage = () => {
    const { id } = useParams<{ id: string }>();
    const { enqueueSnackbar } = useSnackbar();

    // Default schema
    const [schema, setSchema] = useState<any>({
        type: 'object',
        properties: {}
    });
    const [uiSchema, setUiSchema] = useState<any>({});

    useEffect(() => {
        if (id) {
            api.getSchema(id).then(res => {
                setSchema(res.json_schema);
                setUiSchema(res.ui_schema);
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
                    ui_schema: JSON.parse(newUiSchema)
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

    return (
        <Box p={3} height="100vh" display="flex" flexDirection="column">
            <Box display="flex" justifyContent="space-between" mb={2}>
                <Typography variant="h4">בונה טפסים</Typography>
                <Box>
                    <Button variant="outlined" onClick={handleOpenCopy} sx={{ mr: 2 }}>
                        יבא תבנית מחברה אחרת
                    </Button>
                </Box>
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
            <Box mt={2} display="flex" justifyContent="flex-end">
                <Button variant="contained" color="primary" onClick={() => handleSave(JSON.stringify(schema), JSON.stringify(uiSchema))}>
                    שמור תצורה
                </Button>
            </Box>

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
        </Box>
    );
};
