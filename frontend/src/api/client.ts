import axios from 'axios';

// Interfaces
export interface Token {
    access_token: string;
    token_type: string;
}

export interface User {
    id: string;
    username: string;
    email: string;
    full_name: string;
    role: 'admin' | 'technician' | 'helpdesk';
    is_active: boolean;
}

export interface UserCreate {
    username: string;
    email: string;
    password: string;
    full_name?: string;
    role: 'admin' | 'technician' | 'helpdesk';
    is_active?: boolean;
}

export interface UserUpdate {
    full_name?: string;
    email?: string;
    password?: string;
    role?: 'admin' | 'technician' | 'helpdesk';
    is_active?: boolean;
}

const client = axios.create({
    baseURL: '/api',
    headers: {
        'Content-Type': 'application/json',
    },
});

export const setAuthToken = (token: string | null) => {
    if (token) {
        client.defaults.headers.common['Authorization'] = `Bearer ${token}`;
    } else {
        delete client.defaults.headers.common['Authorization'];
    }
};

export interface Company {
    id: string;
    name: string;
    slug: string;
    is_active: boolean;
    created_at: string;
    employee_settings?: {
        labels?: Record<string, string>;
        hidden?: string[]; // field keys
        custom_fields?: string[]; // keys of extra_data to show as columns
    };
    portfolio_data?: {
        general?: { label: string; value: string }[];
        services_location?: { label: string; value: string }[];
        used_services?: { label: string; value: string }[];
    };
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

export interface Employee {
    id: string;
    company_id: string;
    full_name: string;
    email?: string;
    work_phone?: string;
    mobile_phone?: string;
    position?: string;
    username?: string;
    extra_data?: Record<string, any>;
}

export interface KnowledgeArticle {
    id: string;
    company_id: string;
    title: string;
    content: string;
    tags: string[];
    created_at: string;
    updated_at?: string;
}

export interface ArticleSearchResult extends KnowledgeArticle {
    company_name: string;
}

export interface ArticleCreate {
    title: string;
    content?: string;
    tags?: string[];
}

export interface ArticleUpdate {
    title?: string;
    content?: string;
    tags?: string[];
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

    // Employees
    getEmployees: (companyId: string) =>
        client.get<Employee[]>(`/companies/${companyId}/employees/`).then(r => r.data),

    createEmployee: (companyId: string, employee: Partial<Employee>) =>
        client.post<Employee>(`/companies/${companyId}/employees/`, employee).then(r => r.data),

    updateEmployee: (companyId: string, employeeId: string, employee: Partial<Employee>) =>
        client.put<Employee>(`/companies/${companyId}/employees/${employeeId}`, employee).then(r => r.data),

    deleteEmployee: (companyId: string, employeeId: string) =>
        client.delete(`/companies/${companyId}/employees/${employeeId}`).then(r => r.data),

    // Forms
    getSchema: (companyId: string) => client.get<FormSchema>(`/forms/schema/${companyId}`).then(r => r.data),
    saveSchema: (companyId: string, data: any) => client.put<FormSchema>(`/forms/schema/${companyId}`, data).then(r => r.data),
    copySchema: (targetCompanyId: string, sourceCompanyId: string) => client.post<FormSchema>(`/forms/schema/${targetCompanyId}/copy`, { source_company_id: sourceCompanyId }).then(r => r.data),

    // Knowledge Base
    getArticles: async (companyId: string) => {
        const response = await client.get<KnowledgeArticle[]>(`/companies/${companyId}/articles`);
        return response.data;
    },
    getArticle: async (companyId: string, articleId: string) => {
        const response = await client.get<KnowledgeArticle>(`/companies/${companyId}/articles/${articleId}`);
        return response.data;
    },
    createArticle: async (companyId: string, data: ArticleCreate) => {
        const response = await client.post<KnowledgeArticle>(`/companies/${companyId}/articles`, data);
        return response.data;
    },
    updateArticle: async (companyId: string, articleId: string, data: ArticleUpdate) => {
        const response = await client.put<KnowledgeArticle>(`/companies/${companyId}/articles/${articleId}`, data);
        return response.data;
    },
    deleteArticle: async (companyId: string, articleId: string) => {
        await client.delete(`/companies/${companyId}/articles/${articleId}`);
    },
    uploadFile: async (file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        const response = await client.post<{ url: string }>('/upload', formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        });
        return response.data;
    },
    searchArticles: async (query: string) => {
        const response = await client.get<ArticleSearchResult[]>('/search', { params: { q: query } });
        return response.data;
    },

    // Tickets
    submitTicket: (data: any) => client.post('/tickets/', data).then(r => r.data),

    // Auth
    login: (username: string, password: string) => {
        const formData = new URLSearchParams();
        formData.append('username', username);
        formData.append('password', password);
        return client.post<Token>('/auth/token', formData, {
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
        }).then(r => r.data);
    },
    getMe: () => client.get<User>('/auth/me').then(r => r.data),

    // Users (Admin)
    getUsers: () => client.get<User[]>('/users/').then(r => r.data),
    createUser: (data: UserCreate) => client.post<User>('/users/', data).then(r => r.data),
    updateUser: (id: string, data: UserUpdate) => client.put<User>(`/users/${id}`, data).then(r => r.data),
    deleteUser: (id: string) => client.delete(`/users/${id}`).then(r => r.data),
};
