"""Canva integration: log in with a Canva account, autofill your Brand Template, export the result.
Also: generate a brand-new AI image (Canva MCP's generate-image tool) and drop it into the template.

AI video generation is not wired in: Canva has no video-generation endpoint yet, in the plain
REST API or in MCP. See app/services/canva/generator.py for the full fallback order and how
AI image generation reuses the same OAuth login as everything else here.
"""
