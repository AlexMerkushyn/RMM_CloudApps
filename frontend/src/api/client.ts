import axios from 'axios';

const client = axios.create({
    baseURL: '/api',
    headers: {
        'Content-Type': 'application/json',
    },
});

export interface Company {
    id: string;
    name: string;
    slug: string;
    is_active: boolean;
    created_at: string;
}

export interface SmtpConfig {
    id: string;
    company_id?: string;
    host: string;
    port: number;
    username: string;
    use_tls: boolean;
    verify_certs: boolean;
    sender_email: string;
    recipients?: string;
    is_password_set: boolean;
}

export interface ExcelExportRule {
    filename: string;
    trigger_field?: string;
    trigger_value?: string;
    mapping: { form_field: string; excel_header: string }[];
}

export interface FormSchema {
    id: string;
    schema_type: string;
    json_schema: any;
    ui_schema: any;
    excel_export_config?: ExcelExportRule[];
    version: number;
}

export const api = {
    // Companies
    getCompanies: () => client.get<Company[]>('/companies/').then(r => r.data),
    createCompany: (data: Partial<Company>) => client.post<Company>('/companies/', data).then(r => r.data),
    updateCompany: (id: string, data: Partial<Company>) => client.put<Company>(`/companies/${id}`, data).then(r => r.data),
    deleteCompany: (id: string) => client.delete(`/companies/${id}`).then(r => r.data),

    // SMTP
    getSmtp: (companyId: string) => client.get<SmtpConfig>(`/companies/${companyId}/smtp`).then(r => r.data),
    saveSmtp: (companyId: string, data: any) => client.put<SmtpConfig>(`/companies/${companyId}/smtp`, data).then(r => r.data),
    testSmtp: (companyId: string, data: any) => client.post<{ ok: boolean, message: string }>(`/companies/${companyId}/smtp/test`, data).then(r => r.data),

    // Global SMTP
    getGlobalSmtp: () => client.get<SmtpConfig>('/smtp/global').then(r => r.data),
    saveGlobalSmtp: (data: any) => client.put<SmtpConfig>('/smtp/global', data).then(r => r.data),
    testGlobalSmtp: (data: any) => client.post<{ ok: boolean, message: string }>('/smtp/global/test', data).then(r => r.data),

    // Forms
    getSchema: (companyId: string) => client.get<FormSchema>(`/forms/schema/${companyId}`).then(r => r.data),
    saveSchema: (companyId: string, data: any) => client.put<FormSchema>(`/forms/schema/${companyId}`, data).then(r => r.data),
    copySchema: (targetCompanyId: string, sourceCompanyId: string) => client.post<FormSchema>(`/forms/schema/${targetCompanyId}/copy`, { source_company_id: sourceCompanyId }).then(r => r.data),

    // Tickets
    submitTicket: (data: any) => client.post('/tickets/', data).then(r => r.data),
};
