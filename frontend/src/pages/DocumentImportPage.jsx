import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Brain,
  Check,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FileUp,
  History,
  Layers,
  Loader2,
  RefreshCw,
  Save,
  Sparkles,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react';
import Badge from '../components/common/Badge';
import Card from '../components/common/Card';
import StatCard from '../components/common/StatCard';
import { useProductCache } from '../context/useProductCache';
import {
  IS_DOCUMENT_API_CONNECTED,
  SUPPORTED_DOCUMENT_EXTENSIONS,
  confirmDocumentImport,
  fetchDocumentJob,
  fetchMLLearningHistory,
  fetchSupportedFormats,
  submitDocumentFeedback,
  triggerManualRetrain,
  updateExtractedRows,
  updateMLThresholds,
  uploadProductDocument,
} from '../services/documentImportService.js';

const FIELD_LABELS = {
  product_id: 'Product ID',
  sku: 'SKU',
  name: 'Product Name *',
  category: 'Category *',
  brand: 'Brand',
  quantity: 'Quantity *',
  unit: 'Unit',
  purchase_cost: 'Purchase Price *',
  selling_price: 'Selling Price *',
  expiry_date: 'Expiry Date',
  manufacturing_date: 'Manufacturing Date',
  supplier_name: 'Supplier Name',
  batch_number: 'Batch Number',
  barcode: 'Barcode',
  aisle: 'Aisle',
  description: 'Description',
  low_stock_threshold: 'Low Stock Threshold',
  ignore: 'Ignore Column',
};

function tierBadgeVariant(tier) {
  if (tier === 'high') return 'success';
  if (tier === 'medium') return 'warning';
  return 'danger';
}

function rowStatusBadgeVariant(rowStatus) {
  if (rowStatus === 'imported' || rowStatus === 'valid') return 'success';
  if (rowStatus === 'invalid' || rowStatus === 'rejected') return 'danger';
  return 'neutral';
}

export default function DocumentImportPage() {
  const { invalidateProductsCache } = useProductCache();
  const fileInputRef = useRef(null);
  const [activeTab, setActiveTab] = useState('import');
  const [isDragging, setIsDragging] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [isUploading, setIsUploading] = useState(false);
  const [processingLabel, setProcessingLabel] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [noticeMessage, setNoticeMessage] = useState('');

  const [standardFields, setStandardFields] = useState(Object.keys(FIELD_LABELS));
  const [currentJob, setCurrentJob] = useState(null);
  const [mappingDraft, setMappingDraft] = useState([]);
  const [editedRowsMap, setEditedRowsMap] = useState({});
  const [allowDuplicates, setAllowDuplicates] = useState(false);

  const [isSavingFeedback, setIsSavingFeedback] = useState(false);
  const [isSavingRows, setIsSavingRows] = useState(false);
  const [isConfirmingImport, setIsConfirmingImport] = useState(false);
  const [importResult, setImportResult] = useState(null);

  const [learningHistory, setLearningHistory] = useState(null);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [isRetraining, setIsRetraining] = useState(false);
  const [thresholdForm, setThresholdForm] = useState({ high: '0.78', medium: '0.50' });

  const hydrateJobState = useCallback((job) => {
    setCurrentJob(job);
    setMappingDraft(
      (job?.field_mappings || []).map((m) => ({
        ...m,
        confirmed: Boolean(m.confirmed),
      })),
    );
    const nextEdits = {};
    for (const row of job?.rows || []) {
      nextEdits[row.id] = { ...(row.mapped_fields || {}) };
    }
    setEditedRowsMap(nextEdits);
  }, []);

  const refreshLearningHistory = useCallback(async () => {
    if (!IS_DOCUMENT_API_CONNECTED) return;
    setIsLoadingHistory(true);
    try {
      const [hist, fmtInfo] = await Promise.all([
        fetchMLLearningHistory(),
        fetchSupportedFormats(),
      ]);
      setLearningHistory(hist);
      if (Array.isArray(fmtInfo?.standard_fields)) {
        setStandardFields(fmtInfo.standard_fields);
      }
      if (hist?.metrics?.thresholds) {
        setThresholdForm({
          high: String(hist.metrics.thresholds.high_threshold),
          medium: String(hist.metrics.thresholds.medium_threshold),
        });
      }
    } catch (err) {
      setErrorMessage(err.message || 'Failed to load ML learning history.');
    } finally {
      setIsLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    if (!IS_DOCUMENT_API_CONNECTED) return;
    let active = true;
    async function initLoad() {
      try {
        const [hist, fmtInfo] = await Promise.all([
          fetchMLLearningHistory(),
          fetchSupportedFormats(),
        ]);
        if (!active) return;
        setLearningHistory(hist);
        if (Array.isArray(fmtInfo?.standard_fields)) {
          setStandardFields(fmtInfo.standard_fields);
        }
        if (hist?.metrics?.thresholds) {
          setThresholdForm({
            high: String(hist.metrics.thresholds.high_threshold),
            medium: String(hist.metrics.thresholds.medium_threshold),
          });
        }
      } catch (err) {
        if (active) setErrorMessage(err.message || 'Unable to connect to document service.');
      }
    }
    initLoad();
    return () => {
      active = false;
    };
  }, []);

  async function handleFileSelected(file) {
    if (!file) return;
    setErrorMessage('');
    setNoticeMessage('');
    setImportResult(null);
    setIsUploading(true);
    setUploadProgress(5);
    setProcessingLabel('Uploading & running Document AI / OCR + ML Field Mapping...');

    try {
      const job = await uploadProductDocument(file, (pct) => {
        setUploadProgress(pct);
        if (pct >= 100) {
          setProcessingLabel('Extracting tables, predicting mappings, and validating rows...');
        }
      });
      hydrateJobState(job);
      setNoticeMessage(
        `Processed "${job.filename}" (${job.detected_format}, ${job.total_rows_extracted} rows extracted via ${job.extraction_engine}). Review mappings and confirm import.`,
      );
      await refreshLearningHistory();
    } catch (err) {
      setErrorMessage(err.message || 'Document upload or extraction failed.');
    } finally {
      setIsUploading(false);
      setProcessingLabel('');
    }
  }

  function handleDrop(event) {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer?.files?.[0];
    if (file) {
      handleFileSelected(file);
    }
  }

  async function handleSaveMappingFeedback() {
    if (!currentJob) return;
    setIsSavingFeedback(true);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      const payload = {
        mappings: mappingDraft.map((m) => ({
          source_column: m.source_column,
          target_field: m.target_field,
          predicted_field: m.predicted_field || 'ignore',
          confidence_score: Number(m.confidence_score || 0),
          confirmed: true,
        })),
        save_as_verified_examples: true,
        retrain_if_ready: true,
      };
      const res = await submitDocumentFeedback(currentJob.id, payload);
      hydrateJobState(res.job);
      const retrainInfo = res.feedback?.retrained_model
        ? ` Classifier updated to ${res.feedback.retrained_model.model_version}.`
        : '';
      setNoticeMessage(
        `Saved ${res.feedback.saved_mappings_count} verified field mapping(s) (${res.feedback.corrections_count} correction(s)) and re-mapped rows.${retrainInfo}`,
      );
      await refreshLearningHistory();
    } catch (err) {
      setErrorMessage(err.message || 'Failed to save mapping feedback.');
    } finally {
      setIsSavingFeedback(false);
    }
  }

  function handleCellChange(rowId, fieldKey, value) {
    setEditedRowsMap((prev) => ({
      ...prev,
      [rowId]: {
        ...(prev[rowId] || {}),
        [fieldKey]: value,
      },
    }));
  }

  async function handleSaveRowEdits() {
    if (!currentJob) return;
    setIsSavingRows(true);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      const payloadRows = Object.entries(editedRowsMap).map(([rowId, fields]) => ({
        row_id: Number(rowId),
        mapped_fields: fields,
        remove: false,
      }));
      const updatedJob = await updateExtractedRows(currentJob.id, payloadRows);
      hydrateJobState(updatedJob);
      setNoticeMessage(
        `Saved row edits. Validation: ${updatedJob.valid_rows_count} valid, ${updatedJob.invalid_rows_count} needing fixes.`,
      );
    } catch (err) {
      setErrorMessage(err.message || 'Failed to save row edits.');
    } finally {
      setIsSavingRows(false);
    }
  }

  async function handleRemoveRow(rowId) {
    if (!currentJob) return;
    setErrorMessage('');
    try {
      const updatedJob = await updateExtractedRows(currentJob.id, [
        { row_id: rowId, mapped_fields: {}, remove: true },
      ]);
      hydrateJobState(updatedJob);
    } catch (err) {
      setErrorMessage(err.message || 'Failed to remove row.');
    }
  }

  async function handleConfirmImport() {
    if (!currentJob) return;
    setIsConfirmingImport(true);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      // Save any pending inline cell edits before confirming database insert
      const pendingEdits = Object.entries(editedRowsMap).map(([rowId, fields]) => ({
        row_id: Number(rowId),
        mapped_fields: fields,
        remove: false,
      }));
      if (pendingEdits.length > 0) {
        await updateExtractedRows(currentJob.id, pendingEdits);
      }

      const result = await confirmDocumentImport(currentJob.id, {
        import_valid_only: true,
        create_missing_suppliers: true,
        allow_duplicates: allowDuplicates,
      });
      setImportResult(result);
      hydrateJobState(result.job);
      if (result.imported_count > 0) {
        invalidateProductsCache();
      }
      setNoticeMessage(
        `Saved ${result.imported_count} product(s) to the live database (${result.rejected_count} rejected). They are now visible in Products & Database Records.`,
      );
      await refreshLearningHistory();
    } catch (err) {
      setErrorMessage(err.message || 'Database import failed.');
    } finally {
      setIsConfirmingImport(false);
    }
  }

  async function handleInspectHistoricalJob(jobId) {
    setErrorMessage('');
    try {
      const job = await fetchDocumentJob(jobId);
      hydrateJobState(job);
      setActiveTab('import');
    } catch (err) {
      setErrorMessage(err.message || 'Unable to load job details.');
    }
  }

  async function handleRetrainNow() {
    setIsRetraining(true);
    setErrorMessage('');
    setNoticeMessage('');
    try {
      const meta = await triggerManualRetrain();
      setNoticeMessage(
        `Classifier retrained to ${meta.model_version} using ${meta.verified_examples_count} verified example(s).`,
      );
      await refreshLearningHistory();
    } catch (err) {
      setErrorMessage(err.message || 'Failed to retrain classifier.');
    } finally {
      setIsRetraining(false);
    }
  }

  async function handleSaveThresholds(event) {
    event.preventDefault();
    setErrorMessage('');
    setNoticeMessage('');
    try {
      await updateMLThresholds(thresholdForm.high, thresholdForm.medium);
      setNoticeMessage('Updated ML confidence thresholds.');
      await refreshLearningHistory();
    } catch (err) {
      setErrorMessage(err.message || 'Invalid confidence thresholds.');
    }
  }

  const metrics = learningHistory?.metrics || {
    total_documents_processed: 0,
    total_successful_extractions: 0,
    total_imported_products: 0,
    total_verified_field_mappings: 0,
    total_training_examples: 0,
    total_manager_corrections: 0,
    total_low_confidence_predictions: 0,
    current_model_version: 'v1.0-base',
    actual_field_mapping_accuracy: null,
  };

  const accuracyLabel =
    metrics.actual_field_mapping_accuracy === null ||
    metrics.actual_field_mapping_accuracy === undefined
      ? 'No feedback yet'
      : `${(Number(metrics.actual_field_mapping_accuracy) * 100).toFixed(1)}%`;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-white p-6 shadow-xs lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-indigo-700">
            <Brain className="h-4 w-4" aria-hidden="true" />
            <span>Universal Document AI · Continuous ML Learning</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">
            AI Document Learning &amp; Product Import
          </h1>
          <p className="mt-1 text-sm text-slate-500">
            Upload any supplier sheet, invoice, PDF, Word doc, JSON/XML, or scanned image. SmartShelf AI extracts fields, scores mapping confidence, learns from verified corrections, and commits approved products directly into Turso.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/products"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Database className="h-4 w-4 text-emerald-600" aria-hidden="true" />
            <span>View Products Table</span>
          </Link>
          <button
            type="button"
            onClick={refreshLearningHistory}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {errorMessage && (
        <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{errorMessage}</span>
          <button
            type="button"
            onClick={() => setErrorMessage('')}
            aria-label="Dismiss error"
            className="text-rose-500 hover:text-rose-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {noticeMessage && (
        <div className="flex items-start gap-2.5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{noticeMessage}</span>
          <button
            type="button"
            onClick={() => setNoticeMessage('')}
            aria-label="Dismiss notice"
            className="text-emerald-600 hover:text-emerald-900"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Main Section Tabs */}
      <div className="flex items-center gap-2 border-b border-slate-200">
        <button
          type="button"
          onClick={() => setActiveTab('import')}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
            activeTab === 'import'
              ? 'border-indigo-600 text-indigo-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <FileUp className="h-4 w-4" aria-hidden="true" />
          <span>AI Document Learning &amp; Product Import</span>
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('history')}
          className={`inline-flex items-center gap-2 border-b-2 px-4 py-2.5 text-sm font-semibold transition-colors ${
            activeTab === 'history'
              ? 'border-indigo-600 text-indigo-700'
              : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          <History className="h-4 w-4" aria-hidden="true" />
          <span>ML Model Learning History</span>
        </button>
      </div>

      {activeTab === 'import' ? (
        <div className="space-y-6">
          {/* Upload Dropzone Card */}
          <Card
            title="1. Universal Document Upload"
            subtitle="No fixed template required. Supports multi-sheet Excel, CSV, PDF tables, Word docs, TXT, JSON, XML, PNG/JPG photos & scanned PDFs (max 15 MB)."
          >
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleDrop}
              className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed p-8 text-center transition-colors ${
                isDragging
                  ? 'border-indigo-500 bg-indigo-50/70'
                  : 'border-slate-300 bg-slate-50/60 hover:border-indigo-400'
              }`}
            >
              <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-indigo-100 text-indigo-700">
                {isUploading ? (
                  <Loader2 className="h-6 w-6 animate-spin" aria-hidden="true" />
                ) : (
                  <UploadCloud className="h-6 w-6" aria-hidden="true" />
                )}
              </span>

              <h3 className="mt-3 text-sm font-semibold text-slate-900">
                {isUploading
                  ? processingLabel || 'Processing document...'
                  : 'Drag and drop any supplier document here'}
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Formats: {SUPPORTED_DOCUMENT_EXTENSIONS.join(' · ')}
              </p>

              <input
                ref={fileInputRef}
                type="file"
                accept={SUPPORTED_DOCUMENT_EXTENSIONS.join(',')}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleFileSelected(file);
                  e.target.value = '';
                }}
                className="hidden"
              />

              <button
                type="button"
                disabled={isUploading || !IS_DOCUMENT_API_CONNECTED}
                onClick={() => fileInputRef.current?.click()}
                className="mt-4 inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700 disabled:opacity-60"
              >
                <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />
                <span>Browse Files</span>
              </button>

              {isUploading && (
                <div className="mt-4 w-full max-w-md">
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                    <div
                      className="h-full bg-indigo-600 transition-all duration-300"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{uploadProgress}% uploaded</p>
                </div>
              )}
            </div>
          </Card>

          {/* 7-Stage Pipeline Status */}
          {currentJob && (
            <Card
              title={`2. Processing Pipeline — ${currentJob.filename}`}
              subtitle={`Detected format: ${currentJob.detected_format} · Engine: ${currentJob.extraction_engine} · ML Model: ${currentJob.model_version}${currentJob.used_ocr ? ' · OCR Activated' : ''}`}
            >
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
                {(currentJob.processing_stages || []).map((st) => (
                  <div
                    key={st.stage}
                    className={`rounded-lg border p-3 text-xs ${
                      st.status === 'completed'
                        ? 'border-emerald-200 bg-emerald-50/60'
                        : 'border-indigo-200 bg-indigo-50/60'
                    }`}
                  >
                    <div className="flex items-center justify-between font-semibold text-slate-800">
                      <span>Stage {st.stage}</span>
                      {st.status === 'completed' ? (
                        <Check className="h-3.5 w-3.5 text-emerald-600" />
                      ) : (
                        <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                      )}
                    </div>
                    <p className="mt-1 font-medium text-slate-900">{st.name}</p>
                    <p className="mt-0.5 text-[11px] text-slate-600">{st.detail}</p>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* ML Field Mapping Review */}
          {currentJob && mappingDraft.length > 0 && (
            <Card
              title="3. ML Field Mapping Predictions & Continuous Learning Feedback"
              subtitle="High confidence auto-suggested, Medium confidence highlighted for review, Low confidence asks you to confirm. Saving confirmed mappings trains future uploads."
              action={
                <button
                  type="button"
                  disabled={isSavingFeedback}
                  onClick={handleSaveMappingFeedback}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {isSavingFeedback ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Brain className="h-3.5 w-3.5" />
                  )}
                  <span>Confirm Mappings &amp; Learn</span>
                </button>
              }
            >
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
                {mappingDraft.map((m, idx) => (
                  <div
                    key={m.source_column}
                    className="rounded-xl border border-slate-200 bg-slate-50/60 p-3.5 text-xs"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="font-bold text-slate-900">{m.source_column}</p>
                        <p className="mt-0.5 text-[11px] text-slate-500">
                          Samples: {(m.sample_values || []).slice(0, 3).join(', ') || '—'}
                        </p>
                      </div>
                      <Badge variant={tierBadgeVariant(m.confidence_tier)} dot>
                        {m.confidence_tier.toUpperCase()} ({Math.round(Number(m.confidence_score || 0) * 100)}%)
                      </Badge>
                    </div>

                    <div className="mt-2.5 flex items-center gap-2">
                      <select
                        value={m.target_field}
                        onChange={(e) => {
                          const nextVal = e.target.value;
                          setMappingDraft((prev) =>
                            prev.map((item, i) =>
                              i === idx ? { ...item, target_field: nextVal } : item,
                            ),
                          );
                        }}
                        className="w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-800"
                      >
                        {standardFields.map((fieldKey) => (
                          <option key={fieldKey} value={fieldKey}>
                            {FIELD_LABELS[fieldKey] || fieldKey}
                          </option>
                        ))}
                      </select>
                    </div>

                    {m.matched_verified_example && (
                      <p className="mt-1.5 text-[11px] font-medium text-emerald-700">
                        Boosted by verified historical mapping
                      </p>
                    )}
                    {m.confidence_tier === 'low' && (
                      <p className="mt-1.5 text-[11px] font-medium text-rose-700">
                        Low confidence — verify &amp; save to teach the model
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Editable Extraction Preview Table */}
          {currentJob && (
            <Card
              title={`4. Extracted Product Preview (${currentJob.valid_rows_count} valid · ${currentJob.invalid_rows_count} invalid)`}
              subtitle="Edit extracted cells directly, fix validation errors or duplicates, remove unwanted rows, and confirm import into the live Turso/SQLite Products table."
              action={
                <div className="flex flex-wrap items-center gap-2">
                  <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-700">
                    <input
                      type="checkbox"
                      checked={allowDuplicates}
                      onChange={(e) => setAllowDuplicates(e.target.checked)}
                    />
                    <span>Allow Duplicate SKU/Names</span>
                  </label>
                  <button
                    type="button"
                    disabled={isSavingRows}
                    onClick={handleSaveRowEdits}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
                  >
                    <Save className="h-3.5 w-3.5" />
                    <span>{isSavingRows ? 'Validating...' : 'Save & Revalidate'}</span>
                  </button>
                  <button
                    type="button"
                    disabled={isConfirmingImport}
                    onClick={handleConfirmImport}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-60"
                  >
                    {isConfirmingImport ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <Database className="h-3.5 w-3.5" />
                    )}
                    <span>Confirm Import to Database</span>
                  </button>
                </div>
              }
            >
              {importResult && (
                <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
                  <div>
                    <strong>Import Complete:</strong> {importResult.imported_count} product(s) inserted into Turso/SQLite · {importResult.rejected_count} rejected.
                  </div>
                  <Link
                    to="/products"
                    className="rounded-lg bg-emerald-700 px-3 py-1.5 font-semibold text-white hover:bg-emerald-800"
                  >
                    Open Products Dashboard
                  </Link>
                </div>
              )}

              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold uppercase tracking-wider text-slate-500">
                    <tr>
                      <th className="px-2.5 py-2.5">#</th>
                      <th className="px-2.5 py-2.5">Product Name</th>
                      <th className="px-2.5 py-2.5">Category</th>
                      <th className="px-2.5 py-2.5">Qty</th>
                      <th className="px-2.5 py-2.5">Unit</th>
                      <th className="px-2.5 py-2.5">Purchase</th>
                      <th className="px-2.5 py-2.5">Selling</th>
                      <th className="px-2.5 py-2.5">Expiry Date</th>
                      <th className="px-2.5 py-2.5">Supplier</th>
                      <th className="px-2.5 py-2.5">Confidence</th>
                      <th className="px-2.5 py-2.5">Status</th>
                      <th className="px-2.5 py-2.5">Remove</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {(currentJob.rows || [])
                      .filter((r) => r.row_status !== 'removed')
                      .map((row) => {
                        const vals = editedRowsMap[row.id] || row.mapped_fields || {};
                        const confVals = Object.values(row.field_confidences || {});
                        const avgConf = confVals.length
                          ? confVals.reduce((a, b) => a + Number(b), 0) / confVals.length
                          : 0;
                        const avgTier =
                          avgConf >= 0.78 ? 'high' : avgConf >= 0.5 ? 'medium' : 'low';
                        const isLocked = row.row_status === 'imported';

                        return (
                          <tr
                            key={row.id}
                            className={
                              row.validation_errors?.length
                                ? 'bg-rose-50/40'
                                : row.row_status === 'imported'
                                  ? 'bg-emerald-50/40'
                                  : ''
                            }
                          >
                            <td className="px-2.5 py-2 font-mono text-slate-500">
                              {row.row_index + 1}
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.name ?? ''}
                                onChange={(e) => handleCellChange(row.id, 'name', e.target.value)}
                                className="w-40 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                              {row.validation_errors?.length > 0 && (
                                <p className="mt-1 max-w-xs text-[11px] font-medium text-rose-700">
                                  {row.validation_errors.join(' · ')}
                                </p>
                              )}
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.category ?? ''}
                                onChange={(e) => handleCellChange(row.id, 'category', e.target.value)}
                                className="w-28 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.quantity ?? ''}
                                onChange={(e) => handleCellChange(row.id, 'quantity', e.target.value)}
                                className="w-16 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.unit ?? ''}
                                onChange={(e) => handleCellChange(row.id, 'unit', e.target.value)}
                                className="w-16 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.purchase_cost ?? ''}
                                onChange={(e) =>
                                  handleCellChange(row.id, 'purchase_cost', e.target.value)
                                }
                                className="w-20 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.selling_price ?? ''}
                                onChange={(e) =>
                                  handleCellChange(row.id, 'selling_price', e.target.value)
                                }
                                className="w-20 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.expiry_date ?? vals._invalid_expiry_date ?? ''}
                                onChange={(e) =>
                                  handleCellChange(row.id, 'expiry_date', e.target.value)
                                }
                                placeholder="YYYY-MM-DD"
                                className="w-28 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2 py-2">
                              <input
                                type="text"
                                disabled={isLocked}
                                value={vals.supplier_name ?? ''}
                                onChange={(e) =>
                                  handleCellChange(row.id, 'supplier_name', e.target.value)
                                }
                                className="w-28 rounded border border-slate-300 px-2 py-1 text-xs disabled:bg-slate-100"
                              />
                            </td>
                            <td className="px-2.5 py-2">
                              <Badge variant={tierBadgeVariant(avgTier)}>
                                {Math.round(avgConf * 100)}%
                              </Badge>
                            </td>
                            <td className="px-2.5 py-2">
                              <Badge variant={rowStatusBadgeVariant(row.row_status)} dot>
                                {row.row_status}
                              </Badge>
                            </td>
                            <td className="px-2.5 py-2">
                              {!isLocked && (
                                <button
                                  type="button"
                                  onClick={() => handleRemoveRow(row.id)}
                                  aria-label={`Remove row ${row.row_index + 1}`}
                                  className="rounded p-1 text-rose-500 hover:bg-rose-50 hover:text-rose-700"
                                >
                                  <Trash2 className="h-4 w-4" />
                                </button>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>
      ) : (
        /* ML Model Learning History Section */
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Total Documents Processed"
              value={metrics.total_documents_processed}
              helper={`${metrics.total_successful_extractions} successful extraction(s)`}
              icon={FileSpreadsheet}
              tone="indigo"
            />
            <StatCard
              label="Verified Field Mappings"
              value={metrics.total_verified_field_mappings}
              helper={`${metrics.total_training_examples} total classifier training examples`}
              icon={CheckCircle2}
              tone="emerald"
            />
            <StatCard
              label="Manager Corrections"
              value={metrics.total_manager_corrections}
              helper={`${metrics.total_low_confidence_predictions} low-confidence prediction(s)`}
              icon={Layers}
              tone="orange"
            />
            <StatCard
              label="Actual Field Accuracy"
              value={accuracyLabel}
              helper={`Active Model: ${metrics.current_model_version}`}
              icon={Brain}
              tone="green"
            />
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            {/* Threshold & Retrain Controls */}
            <Card
              title="Classifier Controls & Confidence Thresholds"
              subtitle="Classifier trains strictly on curated base terms + manager-verified mappings (never unverified predictions)."
              action={
                <button
                  type="button"
                  disabled={isRetraining}
                  onClick={handleRetrainNow}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {isRetraining ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="h-3.5 w-3.5" />
                  )}
                  <span>Retrain Classifier</span>
                </button>
              }
            >
              <form onSubmit={handleSaveThresholds} className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    High Confidence (&ge;)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.50"
                    max="0.98"
                    value={thresholdForm.high}
                    onChange={(e) =>
                      setThresholdForm((p) => ({ ...p, high: e.target.value }))
                    }
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-slate-700">
                    Medium Confidence (&ge;)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.20"
                    max="0.90"
                    value={thresholdForm.medium}
                    onChange={(e) =>
                      setThresholdForm((p) => ({ ...p, medium: e.target.value }))
                    }
                    className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  />
                </div>
                <div className="flex items-end">
                  <button
                    type="submit"
                    className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Update Thresholds
                  </button>
                </div>
              </form>
            </Card>

            {/* Model Version History */}
            <Card
              title="Model Training Version History"
              subtitle="Recorded classifier updates with genuine verified example counts & cross-validation accuracy."
            >
              {isLoadingHistory ? (
                <p className="text-xs text-slate-500">Loading version history...</p>
              ) : (learningHistory?.model_versions || []).length === 0 ? (
                <p className="text-xs text-slate-500">No training versions logged yet.</p>
              ) : (
                <div className="max-h-56 overflow-y-auto">
                  <table className="min-w-full divide-y divide-slate-200 text-xs">
                    <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                      <tr>
                        <th className="px-2.5 py-2">Version</th>
                        <th className="px-2.5 py-2">Verified</th>
                        <th className="px-2.5 py-2">CV Accuracy</th>
                        <th className="px-2.5 py-2">Trained At</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {(learningHistory?.model_versions || []).map((mv) => (
                        <tr key={mv.id}>
                          <td className="px-2.5 py-2 font-semibold text-slate-800">
                            {mv.version_tag}{' '}
                            {Boolean(mv.is_active) && (
                              <Badge variant="success">Active</Badge>
                            )}
                          </td>
                          <td className="px-2.5 py-2">{mv.verified_examples_count}</td>
                          <td className="px-2.5 py-2">
                            {mv.validation_accuracy != null
                              ? `${(Number(mv.validation_accuracy) * 100).toFixed(1)}%`
                              : '—'}
                          </td>
                          <td className="px-2.5 py-2 text-slate-500">{mv.trained_at}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>

          {/* Verified Mappings Table */}
          <Card
            title="Verified Field Mapping Training Records"
            subtitle="Historical supplier column mappings confirmed or corrected by managers and reused by the ML engine."
          >
            {(learningHistory?.verified_mappings || []).length === 0 ? (
              <p className="text-xs text-slate-500">
                No manager-verified field mappings saved yet. Upload a document and click &ldquo;Confirm Mappings &amp; Learn&rdquo;.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Uploaded Header</th>
                      <th className="px-3 py-2">ML Predicted</th>
                      <th className="px-3 py-2">Verified Target Field</th>
                      <th className="px-3 py-2">Confidence</th>
                      <th className="px-3 py-2">Outcome</th>
                      <th className="px-3 py-2">Model</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(learningHistory?.verified_mappings || []).map((vm) => (
                      <tr key={vm.id}>
                        <td className="px-3 py-2 font-semibold text-slate-900">
                          {vm.source_column}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{vm.predicted_field}</td>
                        <td className="px-3 py-2 font-semibold text-emerald-700">
                          {vm.target_field}
                        </td>
                        <td className="px-3 py-2">
                          <Badge variant={tierBadgeVariant(vm.confidence_tier)}>
                            {Math.round(Number(vm.confidence_score || 0) * 100)}%
                          </Badge>
                        </td>
                        <td className="px-3 py-2">
                          {vm.was_corrected ? (
                            <Badge variant="warning">Corrected by Manager</Badge>
                          ) : (
                            <Badge variant="success">Confirmed Prediction</Badge>
                          )}
                        </td>
                        <td className="px-3 py-2 text-slate-500">{vm.model_version}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Document Processing History */}
          <Card
            title="Document Processing & Import History"
            subtitle="Inspect any processed document, OCR status, and database import counts."
          >
            {(learningHistory?.document_history || []).length === 0 ? (
              <p className="text-xs text-slate-500">No documents processed yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-slate-200 text-xs">
                  <thead className="bg-slate-50 text-left font-semibold text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Filename</th>
                      <th className="px-3 py-2">Format / Engine</th>
                      <th className="px-3 py-2">Extracted</th>
                      <th className="px-3 py-2">Imported / Rejected</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(learningHistory?.document_history || []).map((doc) => (
                      <tr key={doc.id}>
                        <td className="px-3 py-2 font-semibold text-slate-900">
                          {doc.filename}
                        </td>
                        <td className="px-3 py-2 text-slate-600">
                          {doc.detected_format} ({doc.extraction_engine})
                          {Boolean(doc.used_ocr) && ' · OCR'}
                        </td>
                        <td className="px-3 py-2">{doc.total_rows_extracted}</td>
                        <td className="px-3 py-2">
                          {doc.imported_rows_count} / {doc.rejected_rows_count}
                        </td>
                        <td className="px-3 py-2">
                          <Badge
                            variant={
                              doc.processing_status === 'imported'
                                ? 'success'
                                : doc.processing_status === 'failed'
                                  ? 'danger'
                                  : 'warning'
                            }
                          >
                            {doc.processing_status}
                          </Badge>
                        </td>
                        <td className="px-3 py-2">
                          <button
                            type="button"
                            onClick={() => handleInspectHistoricalJob(doc.id)}
                            className="rounded border border-slate-300 px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50"
                          >
                            Inspect
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
