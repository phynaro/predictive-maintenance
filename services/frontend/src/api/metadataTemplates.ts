import client from './client'
import type {
  MetadataTemplate,
  MetadataTemplateCreatePayload,
  MetadataTemplateUpdatePayload,
  MetadataTemplateField,
  MetadataTemplateFieldCreatePayload,
  MetadataTemplateFieldUpdatePayload,
} from '../types'

export const metadataTemplatesApi = {
  list: () =>
    client.get<MetadataTemplate[]>('/metadata-templates').then((r) => r.data),

  create: (payload: MetadataTemplateCreatePayload) =>
    client.post<MetadataTemplate>('/metadata-templates', payload).then((r) => r.data),

  update: (id: string, payload: MetadataTemplateUpdatePayload) =>
    client.patch<MetadataTemplate>(`/metadata-templates/${id}`, payload).then((r) => r.data),

  /** Always a soft delete. wipeValues=true queues an async job to remove field values from all bound devices. */
  delete: (id: string, wipeValues: boolean) =>
    client
      .delete<void>(`/metadata-templates/${id}`, { data: { wipe_values: wipeValues } })
      .then((r) => r.data),

  restore: (id: string) =>
    client.post<MetadataTemplate>(`/metadata-templates/${id}/restore`).then((r) => r.data),

  addField: (id: string, payload: MetadataTemplateFieldCreatePayload) =>
    client
      .post<MetadataTemplateField>(`/metadata-templates/${id}/fields`, payload)
      .then((r) => r.data),

  updateField: (id: string, fieldId: string, payload: MetadataTemplateFieldUpdatePayload) =>
    client
      .patch<MetadataTemplateField>(`/metadata-templates/${id}/fields/${fieldId}`, payload)
      .then((r) => r.data),

  deleteField: (id: string, fieldId: string) =>
    client
      .delete<void>(`/metadata-templates/${id}/fields/${fieldId}`)
      .then((r) => r.data),
}
