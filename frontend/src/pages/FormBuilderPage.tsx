import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Box, Button, Typography, Card, CardContent } from '@mui/material';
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

    return (
        <Box p={3} height="100vh" display="flex" flexDirection="column">
            <Box display="flex" justifyContent="space-between" mb={2}>
                <Typography variant="h4">בונה טפסים</Typography>
                {/* Save is handled inside builder props usually, but let's see how this lib works. 
                     Actually this lib provides onChange. We can add a save button. */}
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
        </Box>
    );
};
