import React, { Component, ErrorInfo, ReactNode } from 'react';
import { Box, Typography, Button } from '@mui/material';

interface Props {
    children: ReactNode;
}

interface State {
    hasError: boolean;
    error: Error | null;
    errorInfo: ErrorInfo | null;
}

export class ErrorBoundary extends Component<Props, State> {
    public state: State = {
        hasError: false,
        error: null,
        errorInfo: null
    };

    public static getDerivedStateFromError(error: Error): State {
        return { hasError: true, error, errorInfo: null };
    }

    public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
        console.error("Uncaught error:", error, errorInfo);
        this.setState({ error, errorInfo });
    }

    public render() {
        if (this.state.hasError) {
            return (
                <Box p={3} border={1} borderColor="error.main" bgcolor="#fff0f0">
                    <Typography variant="h6" color="error" gutterBottom>
                        Something went wrong.
                    </Typography>
                    <Typography variant="body2" component="pre" style={{ whiteSpace: 'pre-wrap' }}>
                        {this.state.error?.toString()}
                    </Typography>
                    <Box mt={2}>
                        <Button variant="outlined" color="error" onClick={() => this.setState({ hasError: false, error: null })}>
                            Try Again
                        </Button>
                    </Box>
                </Box>
            );
        }

        return this.props.children;
    }
}
