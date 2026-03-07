import axios from 'axios';

// Get token from localStorage
const getToken = () => localStorage.getItem('token');

const client = axios.create({
    baseURL: process.env.REACT_APP_API_URL || '/api',
});

// Add auth header to every request if token exists
client.interceptors.request.use((config) => {
    const token = getToken();
    if (token) {
        config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
});

export const api = {
    // Auth
    login: (credentials: any) => client.post('/auth/token', new URLSearchParams(credentials)).then(r => r.data),
    getMe: () => client.get('/users/me').then(r => r.data),

    // Users
    getUsers: () => client.get('/users/').then(r => r.data),
    createUser: (data: any) => client.post('/users/', data).then(r => r.data),
    updateUser: (id: number, data: any) => client.put(`/users/${id}`, data).then(r => r.data),
    deleteUser: (id: number) => client.delete(`/users/${id}`).then(r => r.data),

    // Companies
    getCompanies: () => client.get('/companies/').then(r => r.data),
    createCompany: (data: any) => client.post('/companies/', data).then(r => r.data),
    updateCompany: (id: number, data: any) => client.put(`/companies/${id}`, data).then(r => r.data),
    deleteCompany: (id: number) => client.delete(`/companies/${id}`).then(r => r.data),

    // SMTP Config
    getSmtpConfig: () => client.get('/smtp-config/').then(r => r.data),
    updateSmtpConfig: (data: any) => client.put('/smtp-config/', data).then(r => r.data),
    getGlobalSmtpConfig: () => client.get('/smtp-config/global').then(r => r.data),
    updateGlobalSmtpConfig: (data: any) => client.put('/smtp-config/global', data).then(r => r.data),

    // Forms
    getForms: (companyId: number) => client.get(`/forms/company/${companyId}`).then(r => r.data),
    createForm: (data: any) => client.post('/forms/', data).then(r => r.data),
    updateForm: (id: number, data: any) => client.put(`/forms/${id}`, data).then(r => r.data),
    deleteForm: (id: number) => client.delete(`/forms/${id}`).then(r => r.data),

    // Tickets
    getTickets: (filters: any = {}) => client.get('/tickets/', { params: filters }).then(r => r.data),
    getTicket: (id: number) => client.get(`/tickets/${id}`).then(r => r.data),
    createTicket: (data: any) => client.post('/tickets/', data).then(r => r.data),
    updateTicket: (id: number, data: any) => client.put(`/tickets/${id}`, data).then(r => r.data),
    deleteTicket: (id: number) => client.delete(`/tickets/${id}`).then(r => r.data),
    getTicketHistory: (id: number) => client.get(`/tickets/${id}/history`).then(r => r.data),
    addTicketComment: (id: number, data: any) => client.post(`/tickets/${id}/comments`, data).then(r => r.data),

    // Employees
    getEmployees: (companyId: number) => client.get(`/employees/company/${companyId}`).then(r => r.data),
    createEmployee: (data: any) => client.post('/employees/', data).then(r => r.data),
    updateEmployee: (id: number, data: any) => client.put(`/employees/${id}`, data).then(r => r.data),
    deleteEmployee: (id: number) => client.delete(`/employees/${id}`).then(r => r.data),

    // Knowledge Base
    getArticles: (filters: any = {}) => client.get('/knowledge/', { params: filters }).then(r => r.data),
    getArticle: (id: number) => client.get(`/knowledge/${id}`).then(r => r.data),
    createArticle: (data: any) => client.post('/knowledge/', data).then(r => r.data),
    updateArticle: (id: number, data: any) => client.put(`/knowledge/${id}`, data).then(r => r.data),
    deleteArticle: (id: number) => client.delete(`/knowledge/${id}`).then(r => r.data),
    importArticles: (companyId: number, files: File[]) => {
        const formData = new FormData();
        files.forEach(file => formData.append('files', file));
        return client.post(`/knowledge/import/${companyId}`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        }).then(r => r.data);
    },
    getArticleAttachments: (articleId: number) => client.get(`/article-attachments/article/${articleId}`).then(r => r.data),
    uploadArticleAttachment: (articleId: number, file: File) => {
        const formData = new FormData();
        formData.append('file', file);
        return client.post(`/article-attachments/upload/${articleId}`, formData, {
            headers: { 'Content-Type': 'multipart/form-data' }
        }).then(r => r.data);
    },
    deleteArticleAttachment: (id: number) => client.delete(`/article-attachments/${id}`).then(r => r.data),

    // Company Notes
    getCompanyNotes: (companyId: number) => client.get(`/company-notes/company/${companyId}`).then(r => r.data),
    createCompanyNote: (data: any) => client.post('/company-notes/', data).then(r => r.data),
    updateCompanyNote: (id: number, data: any) => client.put(`/company-notes/${id}`, data).then(r => r.data),
    deleteCompanyNote: (id: number) => client.delete(`/company-notes/${id}`).then(r => r.data),

    // Domains
    getDomains: (companyId: number) => client.get(`/domains/company/${companyId}`).then(r => r.data),
    createDomain: (data: any) => client.post('/domains/', data).then(r => r.data),
    updateDomain: (id: number, data: any) => client.put(`/domains/${id}`, data).then(r => r.data),
    deleteDomain: (id: number) => client.delete(`/domains/${id}`).then(r => r.data),
    refreshDomain: (id: number) => client.post(`/domains/${id}/refresh`).then(r => r.data),
    getDomainSettings: (domainId: number) => client.get(`/domain-settings/domain/${domainId}`).then(r => r.data),
    updateDomainSettings: (id: number, data: any) => client.put(`/domain-settings/${id}`, data).then(r => r.data),
    getDomainRecipients: (domainId: number) => client.get(`/domain-recipients/domain/${domainId}`).then(r => r.data),
    addDomainRecipient: (data: any) => client.post('/domain-recipients/', data).then(r => r.data),
    deleteDomainRecipient: (id: number) => client.delete(`/domain-recipients/${id}`).then(r => r.data),

    // Topology
    getTopology: (companyId: number) => client.get(`/topology/${companyId}`).then(r => r.data),
    saveTopology: (companyId: number, data: any) => client.post(`/topology/${companyId}`, data).then(r => r.data),

    // Backup & Restore
    getBackupSettings: () =>
        client.get<{ 
            id: number, 
            backup_path: string,
            auto_backup_enabled: boolean,
            auto_backup_day: number,
            auto_backup_hour: number
        }>('/backup/settings').then(r => r.data),
    updateBackupSettings: (data: { 
        backup_path: string,
        auto_backup_enabled: boolean,
        auto_backup_day: number,
        auto_backup_hour: number
    }) =>
        client.put<{ 
            id: number, 
            backup_path: string,
            auto_backup_enabled: boolean,
            auto_backup_day: number,
            auto_backup_hour: number
        }>('/backup/settings', data).then(r => r.data),

    createBackup: () =>
        client.post<{ task_id: string, message: string }>('/backup/create').then(r => r.data),

    getBackupStatus: (taskId: string) =>
        client.get<{ task_id: string, status: string, result: any }>(`/backup/status/${taskId}`).then(r => r.data),

    listBackups: () =>
        client.get<{ filename: string, size: number, created_at: string }[]>(`/backup/list`).then(r => r.data),

    exploreDirectory: (path: string = '') =>
        client.get<{ current: string, parent: string, directories: { name: string, path: string }[], is_root: boolean }>(`/backup/explore?path=${encodeURIComponent(path)}`).then(r => r.data),

    restoreBackup: (filename: string) =>
        client.post<{ task_id: string, message: string }>(`/backup/restore/${filename}`).then(r => r.data),
    deleteBackup: (filename: string) =>
        client.delete<{ message: string }>(`/backup/${filename}`).then(r => r.data),
};
