export const processingStages = [
  'Opening your paper', 'Extracting document content', 'Organizing sections, tables, and figures',
  'Preparing the paper for questions', 'Running final checks',
];
export function processingLabel(stage: number): string {
  return processingStages[stage - 1] || 'Waiting to start';
}
