import React, { useState, useEffect } from 'react';
import { Box, Typography, Paper, Alert } from '@mui/material';
import AsyncSelect from 'react-select/async';
import Form from '@rjsf/mui';
import validator from '@rjsf/validator-ajv8';
import { api, Company } from '../api/client';
import { useSnackbar } from 'notistack';

export const TicketSubmissionPage = () => {
    const [selectedCompany, setSelectedCompany] = useState<Company | null>(null);
    const [schema, setSchema] = useState<any>(null);
    const [uiSchema, setUiSchema] = useState<any>(null);
    const [successId, setSuccessId] = useState<string | null>(null);
    const { enqueueSnackbar } = useSnackbar();

    const loadOptions = (inputValue: string, callback: (options: Company[]) => void) => {
        if (!inputValue || inputValue.length < 1) {
            callback([]);
            return;
        }
        api.getCompanies().then(companies => {
            const filtered = companies.filter(c => c.is_active !== false && c.name.toLowerCase().includes(inputValue.toLowerCase()));
            callback(filtered);
        });
    };

    useEffect(() => {
        if (selectedCompany) {
            setSchema(null);
            setSuccessId(null);
            api.getSchema(selectedCompany.id)
                .then(res => {
                    setSchema(res.json_schema);
                    setUiSchema(res.ui_schema || {});
                })
                .catch(err => {
                    enqueueSnackbar("לא נמצא טופס עבור חברה זו", { variant: 'warning' });
                });
        }
    }, [selectedCompany]);

    const handleSubmit = async ({ formData }: any) => {
        if (!selectedCompany) return;

        try {
            const ticket = {
                company_id: selectedCompany.id,
                ticket_type: formData.ticket_type || "General", // Fallback if schema doesn't have it
                form_data: formData
            };
            const res = await api.submitTicket(ticket);
            setSuccessId(res.id);
            enqueueSnackbar("הקריאה נוצרה בהצלחה!", { variant: 'success' });
            // Clear form? maybe later
        } catch (e: any) {
            const msg = e.response?.data?.detail || "שגיאה בשליחת הטופס";
            enqueueSnackbar(msg, { variant: 'error' });
        }
    };

    return (
        <Box p={3} maxWidth={800} mx="auto">
            <Typography variant="h4" mb={3} align="center">פתיחת קריאה חדשה</Typography>

            {successId ? (
                <Alert severity="success" sx={{ mb: 3 }}>
                    הקריאה נוצרה בהצלחה! מספר קריאה: {successId}. בדוק את המייל שלך.
                    <br />
                    <a href="#" onClick={(e) => { e.preventDefault(); setSuccessId(null); setSchema(null); setSelectedCompany(null); }}>פתח קריאה נוספת</a>
                </Alert>
            ) : (
                <Paper sx={{ p: 4 }}>
                    <Box mb={4}>
                        <Typography gutterBottom>בחר ארגון:</Typography>
                        <AsyncSelect
                            cacheOptions
                            loadOptions={loadOptions as any}
                            getOptionLabel={(c: Company) => c.name}
                            getOptionValue={(c: Company) => c.id}
                            onChange={(val) => setSelectedCompany(val as Company)}
                            value={selectedCompany}
                            placeholder="חפש או בחר..."
                            noOptionsMessage={({ inputValue }: { inputValue: string }) => inputValue.length < 1 ? "הקלד לחיפוש..." : "לא נמצאו תוצאות"}
                            loadingMessage={() => "טוען..."}
                            components={{ DropdownIndicator: () => null, IndicatorSeparator: () => null }}
                        />
                    </Box>

                    {selectedCompany && !schema && (
                        <Typography color="textSecondary">טוען טופס...</Typography>
                    )}

                    {selectedCompany && schema && (
                        <Box borderTop={1} borderColor="divider" pt={3}>
                            <Form
                                schema={schema}
                                uiSchema={uiSchema}
                                validator={validator}
                                onSubmit={handleSubmit}
                            />
                        </Box>
                    )}
                </Paper>
            )}
        </Box>
    );
};
